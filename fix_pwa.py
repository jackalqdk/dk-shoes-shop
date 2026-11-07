import pathlib, os

# 1. Create manifest.json
manifest = """{
  "name": "DK Shoes - Quality Footwear",
  "short_name": "DK Shoes",
  "description": "Shop quality shoes with delivery across Nigeria.",
  "start_url": "/",
  "display": "standalone",
  "background_color": "#ffffff",
  "theme_color": "#f68b1e",
  "orientation": "portrait",
  "icons": [
    {"src": "/static/images/icon-192.png", "sizes": "192x192", "type": "image/png"},
    {"src": "/static/images/icon-512.png", "sizes": "512x512", "type": "image/png"}
  ]
}"""
pathlib.Path('static/manifest.json').write_text(manifest, encoding='utf-8')
print('manifest created')

# 2. Add PWA tags to all templates
tag = """<link rel="manifest" href="{{ url_for('static', filename='manifest.json') }}">
<meta name="theme-color" content="#f68b1e">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="DK Shoes">
<link rel="apple-touch-icon" href="{{ url_for('static', filename='images/icon-192.png') }}">
"""

for r, _, fs in os.walk('templates'):
    for f in fs:
        if f.endswith('.html'):
            p = pathlib.Path(os.path.join(r, f))
            text = p.read_text(encoding='utf-8', errors='ignore')
            if 'manifest' not in text and '<head>' in text:
                text = text.replace('<head>', '<head>\n' + tag, 1)
                p.write_text(text, encoding='utf-8')
                print(f'Fixed {f}')
print('DONE!')