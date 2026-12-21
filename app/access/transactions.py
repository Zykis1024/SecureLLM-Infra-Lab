"""Redis scripts kept with the Python sources in the closed image build context."""

# Only the operator's bootstrap command can create a budget namespace.
INIT = """
if redis.call('EXISTS', KEYS[1]) == 1 then
    if redis.call('HGET', KEYS[1], 'config') == ARGV[1] then return 0 end
    return -1
end
redis.call('HSET', KEYS[1], 'config', ARGV[1], 'day', 0, 'daily', 0, 'total', 0,
           'outstanding', 0)
return 1
"""

CLOCK = """
if redis.call('HGET', KEYS[1], 'config') ~= ARGV[1] then
    return redis.error_reply('quota_config')
end
local clock = redis.call('TIME')
local now = tonumber(clock[1])*1000000 + tonumber(clock[2])
"""

# The same sorted-set member is both the admission and the deduplication record.
# Use an open left boundary, including for requests arriving in the same microsecond.
ADMIT = (
    CLOCK
    + """
local log = KEYS[2]
local limit, window, retention = tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4])
local member = ARGV[5]
local newest = redis.call('ZREVRANGE', log, 0, 0, 'WITHSCORES')
if newest[2] and tonumber(newest[2]) > now then return redis.error_reply('clock_reversed') end
redis.call('ZREMRANGEBYSCORE', log, '-inf', now-retention)
if redis.call('ZSCORE', log, member) then return {2,0} end
local lower = '(' .. string.format('%.0f', now-window)
local count = redis.call('ZCOUNT', log, lower, '+inf')
if count >= limit then
    local first = redis.call('ZRANGEBYSCORE', log, lower, '+inf', 'WITHSCORES', 'LIMIT', 0, 1)
    return {0,math.max(1, math.ceil((tonumber(first[2])+window-now)/1000000))}
end
redis.call('ZADD', log, now, member)
redis.call('PEXPIRE', log, math.ceil(retention/1000)+1)
return {1,limit-count-1}
"""
)

# One authoritative ledger for all clients of the same provider account.
# Expiry refunds unissued holds and retains unresolved sent tickets for review.
BUDGET = (
    CLOCK
    + """
local book, expiry = KEYS[1], KEYS[2]
local action, ticket, value = ARGV[2], ARGV[3], tonumber(ARGV[4])
local daily_cap, total_cap, lease = tonumber(ARGV[5]), tonumber(ARGV[6]), tonumber(ARGV[7])
local day = math.floor((tonumber(clock[1])+28800)/86400)
local old = redis.call('HMGET', book, 'day', 'daily', 'total')
local last, daily, total = tonumber(old[1]), tonumber(old[2]), tonumber(old[3])
if not last or not daily or not total or day < last or daily < 0 or total < daily then
    return redis.error_reply('budget_state')
end
if day > last then
    daily = 0
    redis.call('HSET', book, 'daily', 0, 'day', day)
end
local outstanding = tonumber(redis.call('HGET', book, 'outstanding'))
if not outstanding or outstanding < 0 or outstanding > 4096 then
    return redis.error_reply('outstanding_state')
end
local function adjust(delta, origin)
    total = total + delta
    if origin == day then daily = daily + delta end
    if total < daily or daily < 0 then error('budget_state') end
end
local function read(id)
    local text = redis.call('HGET', book, id)
    if not text then return nil end
    local phase, amount, origin = string.match(text, '^(%a+):(%d+):(%d+)$')
    if not origin then error('ticket_state') end
    return phase, tonumber(amount), tonumber(origin)
end
local function store(phase, amount, origin, duration)
    redis.call('ZADD', expiry, now+duration, ticket)
    redis.call('HSET', book, 'daily', daily, 'total', total,
               'outstanding', outstanding, ticket, phase .. ':' .. amount .. ':' .. origin)
end
local expired = redis.call('ZRANGEBYSCORE', expiry, '-inf', now, 'LIMIT', 0, 128)
local refunded = 0
for _, id in ipairs(expired) do
    local phase, amount, origin = read(id)
    if phase == 'held' then
        adjust(-amount, origin)
        refunded = refunded + 1
    end
    if phase == 'sent' then
        redis.call('HSET', book, id, 'review:' .. amount .. ':' .. origin)
    else
        redis.call('HDEL', book, id, 'proof:' .. id)
    end
    redis.call('ZREM', expiry, id)
end
if refunded > 0 then redis.call('HSET', book, 'daily', daily, 'total', total) end
local function reply(code) return {code,daily,total,refunded} end
if action == 'snapshot' then return reply(1) end
local phase, amount, origin = read(ticket)
if action == 'reserve' then
    if phase then return reply(-1) end
    if daily+value > daily_cap or total+value > total_cap then return reply(0) end
    adjust(value, day)
    store('held', value, day, lease)
    return reply(1)
end
if not phase then return reply(-1) end
if action == 'reconcile' then
    local proof = ARGV[8]
    local key = 'proof:' .. ticket
    if phase == 'resolved' and value == amount and redis.call('HGET', book, key) == proof then
        return reply(2)
    end
    if phase ~= 'review' or outstanding < 1 or amount ~= tonumber(ARGV[9]) then
        return reply(-1)
    end
    adjust(value-amount, origin)
    outstanding = outstanding - 1
    redis.call('HSET', book, key, proof)
    store('resolved', value, origin, 180000000)
    return reply(1)
end
local deadline = tonumber(redis.call('ZSCORE', expiry, ticket))
if not deadline or deadline <= now then return reply(-1) end
local lifetime = 180000000
if action == 'dispatch' and phase == 'held' then
    if outstanding >= 4096 then return reply(-1) end
    outstanding = outstanding + 1
    store('sent', amount, origin, lifetime)
elseif action == 'cancel' and phase == 'held' then
    adjust(-amount, origin)
    store('cancelled', 0, origin, lifetime)
elseif action == 'settle' and phase == 'sent' then
    if outstanding < 1 then return reply(-1) end
    outstanding = outstanding - 1
    adjust(value-amount, origin)
    store('paid', value, origin, lifetime)
elseif (action == 'settle' and phase == 'paid' and value == amount)
        or (action == 'cancel' and phase == 'cancelled') then
    return reply(2)
else
    return reply(-1)
end
return reply(1)
"""
)
