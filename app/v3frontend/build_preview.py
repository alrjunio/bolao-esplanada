from pathlib import Path
from jinja2 import Environment, FileSystemLoader
p=Path(__file__).resolve().parent
env=Environment(loader=FileSystemLoader(p/'templates'), autoescape=True)
(p/'index.html').write_text(env.get_template('base.html').render(asset_prefix='static'), encoding='utf-8')
