import pathlib, glob

best_code = '''
<!-- DAN KABO MART FLOATING BUTTONS - BEST -->
<style>
.float-btn{position:fixed;width:46px;height:46px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:20px;box-shadow:0 4px 12px rgba(0,0,0,0.28);z-index:999;text-decoration:none;border:none;cursor:pointer;transition:0.2s}
.float-btn:hover{transform:scale(1.12)}
#backBtn{bottom:80px;left:12px;background:#fff;color:#333;border:1px solid #ddd}
#topBtn{bottom:135px;right:12px;background:#222;color:#fff;display:none}
#callBtn{bottom:80px;right:72px;background:#007bff;color:#fff}
#whatsappBtn{bottom:80px;right:12px;background:#25D366;color:#fff;font-size:22px}
@media(max-width:600px){#callBtn{right:68px}}
</style>
<button id="backBtn" class="float-btn" onclick="history.back()" title="Go Back">←</button>
<button id="topBtn" class="float-btn" onclick="window.scrollTo({top:0,behavior:'smooth'})" title="Top">↑</button>
<a id="callBtn" class="float-btn" href="tel:+2349072488838" title="Call Us">📞</a>
<a id="whatsappBtn" class="float-btn" href="https://wa.me/2349072488838?text=Hello%20DK%20Shoes%20I%20want%20to%20buy%20shoes" target="_blank" title="WhatsApp">💬</a>
<script>window.addEventListener('scroll',function(){var b=document.getElementById('topBtn');if(b)b.style.display=window.scrollY>300?'flex':'none'});</script>
<!-- END BEST BUTTONS -->
'''

for f in glob.glob('templates/*.html'):
    txt = pathlib.Path(f).read_text(encoding='utf-8')
    if 'backBtn' in txt:
        print(f'Skip {f}')
        continue
    if '</body>' in txt:
        pathlib.Path(f).write_text(txt.replace('</body>', best_code + '\n</body>'), encoding='utf-8')
        print(f'Added to {f}')

print('DONE - Best buttons added!')