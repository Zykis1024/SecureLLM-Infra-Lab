"""In-process permit for one disposable destination. No credential or remote write path."""

import re
from time import time

from scripts.docker.images import TARGETS, encoded, sha

from .core import require

REPO = "Zykis1024/SecureLLM-Infra-Lab"
RID = "1493451478"
PACKAGES = {t: "ghcr.io/zykis1024/securellm-infra-lab-" + t for t in TARGETS}


def private_plan(identity, version):
    return dict(
        repository=REPO,
        repository_id=RID,
        identity=identity,
        version=version,
        platform="linux/amd64",
        targets=PACKAGES,
        visibility="private",
        status="BLOCKED",
        reason="No verified approval channel or package access",
    )


def bound(candidate):
    return sha(encoded(candidate))


def validate(candidate):
    require(
        set(candidate)
        == set(
            "repo id operation intent instance slot platform source version "
            "config targets evidence".split()
        ),
        "Candidate fields",
    )
    require(
        candidate["repo"] == REPO
        and candidate["id"] == RID
        and candidate["intent"] == "loopback"
        and re.fullmatch("sl46-[a-f0-9]{32}", candidate["instance"])
        and re.fullmatch("[a-f0-9]{32}", candidate["operation"])
        and candidate["slot"] in ("a", "b")
        and candidate["platform"] in ("linux/amd64", "linux/arm64"),
        "Scope",
    )
    require(
        set(candidate["targets"]) == set(TARGETS)
        and len(set(candidate["targets"].values())) == 3
        and all(re.fullmatch("sha256:[a-f0-9]{64}", d) for d in candidate["targets"].values()),
        "Incomplete image set",
    )
    require(
        all(re.fullmatch("[a-f0-9]{40}", candidate["source"][k]) for k in ("checkout", "tree"))
        and all(re.fullmatch("[a-f0-9]{64}", candidate[k]) for k in ("config", "evidence")),
        "Source or evidence",
    )


class Permit:
    """Local simulation within an owned server lifetime. Never an external approval."""

    def __init__(self, candidate, server, *, clock=time):
        validate(candidate)
        server.owner()
        require(server.name == candidate["instance"], "Invalid scope")
        self.server = server
        self.clock = clock
        self.issued = int(clock())
        self.expires = self.issued + 1800
        self.digest = bound(candidate)
        self.status = "approved"
        self.done = {}

    def check(self, candidate):
        require(self.status in {"approved", "partial", "publishing"}, "Inactive permit")
        require(self.issued <= self.clock() < self.expires, "Expired permit")
        require(
            self.digest == bound(candidate) and self.server.name == candidate["instance"],
            "Approval drift",
        )
        self.server.owner()

    def write(self, candidate, target, source):
        self.check(candidate)
        expected = candidate["targets"][target]
        self.status = "publishing"
        result, alias, reused = self.server.deliver(
            candidate["slot"], target, source, candidate["platform"], expected
        )
        require(
            result["top"] == expected and (target not in self.done or reused), "Resume mismatch"
        )
        self.done[target] = expected
        self.status = "partial" if len(self.done) < 3 else "published_unverified"
        return result, alias, reused

    def finish(self, candidate, observed):
        require(
            self.status == "published_unverified"
            and self.done == candidate["targets"] == observed
            and self.digest == bound(candidate)
            and self.issued <= self.clock() < self.expires,
            "Incomplete or expired delivery",
        )
        self.status = "verified"
        return dict(
            kind="loopback-only",
            digest=self.digest,
            issued=self.issued,
            expires=self.expires,
            status=self.status,
        )
