import os
for root,_,files in os.walk("templates"):
 for f in files:
  if f.endswith(".html"):
   p=os.path.join(root,f)
   t=open(p,encoding="utf-8",errors="ignore").read()
   if "static', filename='images/' +" in t:
    t=t.replace("{{ url_for('static', filename='images/' + product.image) }}","{{ product.image }}")
    t=t.replace("{{ url_for('static', filename='images/' + item.product.image) }}","{{ item.product.image }}")
    open(p,"w",encoding="utf-8").write(t)
    print(f"Fixed {p}")
print("ALL DONE")