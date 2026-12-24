from pathlib import Path
import json
dist=Path('frontend/dist')
types={'.css':'text/css','.js':'text/javascript','.html':'text/html','.svg':'image/svg+xml'}
files={'/'+p.relative_to(dist).as_posix():[types[p.suffix]+'; charset=utf-8',p.read_text()] for p in dist.rglob('*') if p.is_file() and (p.name in ['index.html','relay.svg'] or p.parent==dist/'assets')}
Path('.relay/_worker.js').write_text(Path('hosting/pages.mjs').read_text()+'\nconst FILES='+json.dumps(files,ensure_ascii=False))
