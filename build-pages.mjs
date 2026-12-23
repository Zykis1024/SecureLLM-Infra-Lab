// Run node build-pages.mjs from this branch after changing the shared index.html.
import {readFileSync, writeFileSync} from 'node:fs'

const template=readFileSync('index.html','utf8')
for(const [id,repo,description] of [
  ['gateway','SecureLLM-Infra-Lab','Follow three chat requests through a FastAPI gateway. See which inputs reach the model and when an email is masked.'],
  ['model','ModelShield-CPP','Watch a C++20 loader reject a tampered model and a valid but stale release. Compare memory use with shared CPU weights.'],
  ['audit','BinaryGuard','See why one ELF passes the inference policy and fails the publishing policy. Reproduce the CI decision without executing the binary.']
]){
  const page=template
    .replace('Inference Lab · Three open-source security tools',repo+' · Inference Lab')
    .replace('Inference Lab · Zykis1024',repo+' · Inference Lab')
    .replace(/(description" content=")[^"]+/g,'$1'+description)
    .replace('SecureLLM-Infra-Lab/">','SecureLLM-Infra-Lab/'+id+'.html">')
    .replace('media/lab.png','media/'+id+'-share.png')
    .replace('href="media/gateway.svg"','href="media/'+id+'.svg"')
    .replace('data-tool="gateway"','data-tool="'+id+'"')
  if(!page.includes('/'+id+'.html"')||!page.includes('/'+id+'-share.png"'))throw Error(id)
  writeFileSync(id+'.html',page)
}
