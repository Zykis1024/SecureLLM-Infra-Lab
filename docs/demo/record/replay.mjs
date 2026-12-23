// Node 18+. Read only selected lines from a fresh demo transcript.
// Generate vector frames for the README and the web player.
import fs from 'node:fs'
import path from 'node:path'
const [id, log, output] = process.argv.slice(2)
const data = fs.readFileSync(log,'utf8').trim().split(/\r?\n/)
function line(prefix) {
  const lines = data.filter(l => l.startsWith(prefix))
  if (lines.length !== 1 || lines[0].length > 78) throw Error('Check transcript for '+ prefix)
  return lines[0]
}
const shows = {
  gateway: ['SecureLLM-Infra-Lab','#55f7c6','#0c2428','python -B -m docs.demo.report',[
    ['ALLOW','hello','Mock: hello',['ALLOW ']],
    ['MASK','demo@example.com','Mock: [EMAIL]',['MASK ']],
    ['BLOCK','[DEMO_BLOCK]','No model call',['BLOCK ']]
  ]],
  model: ['ModelShield-CPP','#c7acff','#211931','sh examples/quickstart.sh',[
    ['PACK','131,075 bytes','Sealed package',['PACK ','VERIFY ']],
    ['VERIFY','Changed signature','Rejected',['REJECT  changed','REJECT  damaged']],
    ['ROTATE','Release 2','Reject release 1',['ADMIT ','ROTATE ','REJECT  rollback']],
    ['RECOVER','One-use permit','Reject reuse',['RECOVER ','REJECT  recovery','RESTART ']]
  ]],
  audit: ['BinaryGuard','#ffbd68','#231d1b','sh examples/release_gate.sh --docker',[
    ['CHECK','Two ELF files','10 rules passed',['PASS ']],
    ['POLICY','libm.so.6','Publisher denied',['REJECT ']],
    ['CI GATE','Policy rejected','Release stopped',['ERROR ','OK ','BLOCK ']]
  ]]
}
const [name,a,base,cmd,scenes] = shows[id]
const escape = s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const text=(x,y,s,size,c='#f1f7ff',style='')=>'<text x="'+x+'" y="'+y+'" font-size="'+size+'" fill="'+c+'" '+style+'>'+escape(s)+'</text>'
const box=(x,y,w,h,c,r=0)=>'<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+c+'"/>'
const status = s=> /^(ERROR|REJECT|BLOCK)/.test(s)?'#ff9485':a
fs.mkdirSync(output,{recursive:true})
let k=0
const captions=[]
for (const [i,[label,input,result,keys]] of scenes.entries()) {
  const rows=keys.map(line)
  const command=id==='model' && i>=2?'python3 -I examples/trust_demo.py --cli build/quickstart/modelshield-cli':cmd
  const start=String(i*4).padStart(2,'0'),end=String(i*4+4).padStart(2,'0')
  captions.push('00:00:'+start+'.000 --> 00:00:'+end+'.000\n'+input+' → '+result+'\n'+rows.join('\n'))
  for(let f=0;f<24;f++) {
    let svg='<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="408" viewBox="0 0 1120 408"><g font-family="Menlo,monospace" xml:space="preserve">'+box(0,0,1120,408,base)
    for(let j=0;j<3;j++)svg+='<circle cx="'+(38+21*j)+'" cy="35" r="6" fill="'+['#ff8173','#ffd279','#61d495'][j]+'"/>'
    svg+=text(105,42,name,21)+text(1083,42,'REPLAY    0'+(i+1)+' / 0'+scenes.length,19,a,'text-anchor="end"')
    svg+=box(0,69,1120,1,'#ffffff32')+text(40,116,label,22,a,'font-weight="bold" letter-spacing="3"')
    svg+=text(38,179,input,43,'#f5f7ff','font-family="Helvetica Neue,Arial,sans-serif" font-weight="bold"')
    svg+=text(543,179,'→',40,a)+text(608,179,result,43,a,'font-family="Helvetica Neue,Arial,sans-serif" font-weight="bold"')
    const tick=i===0 ? 23 : f
    svg+=text(40,240,'$ '+command.slice(0,Math.ceil(command.length*Math.min(1,(tick+1)/5)))+(tick<4?'▌':''),21,'#cad3e1')
    const visible=Math.max(0, Math.min(rows.length,Math.floor((tick-5)/2)+1))
    rows.slice(0,visible).forEach((row,j)=>{
      const word=row.split(' ')[0]
      svg+=text(40,288+j*37,word,23,status(row),'font-weight="bold"')
      svg+=text(40+13.85*word.length,288+j*37,row.slice(word.length),23)
    })
    for(let x=0;x<scenes.length;x++) {
      const w=(1120-8*(scenes.length-1))/scenes.length
      svg+=box(x*(w+8),401,w,7,'#ffffff35')
      if(x<=i)svg+=box(x*(w+8),401,x<i?w:w*(f+1)/24,7,a)
    }
    svg+='</g></svg>'
    fs.writeFileSync(path.join(output,'frame'+String(k++).padStart(3,'0')+'.svg'),svg)
  }
}
fs.writeFileSync(path.join(output,'replay.vtt'),'WEBVTT\n\n'+captions.join('\n\n')+'\n')
