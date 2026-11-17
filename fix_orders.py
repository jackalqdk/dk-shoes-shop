with open("app.py", "r", encoding="utf-8") as f:
    code = f.read()

wrong = """                for pid, qty in items_dict.items():
                p = db.session.get(Product, int(pid))
                if p:
                    # qty can be 2 OR {"qty":2, "size":"42"}
                    size = ""
                    q = qty
                    if isinstance(qty, dict):
                        q = qty.get("qty", 1)
                        size = qty.get("size", "")
                    plist.append({"product": p, "qty": int(q), "subtotal": p.price * int(q), "size": size})"""

right = """                for pid, qty in items_dict.items():
                    p = db.session.get(Product, int(pid))
                    if p:
                        # qty can be 2 OR {"qty":2, "size":"42"}
                        size = ""
                        q = qty
                        if isinstance(qty, dict):
                            q = qty.get("qty", 1)
                            size = qty.get("size", "")
                        plist.append({"product": p, "qty": int(q), "subtotal": p.price * int(q), "size": size})"""

if wrong in code:
    code = code.replace(wrong, right)
    with open("app.py", "w", encoding="utf-8") as f:
        f.write(code)
    print("FIXED! Orders error is gone!")
else:
    print("Already fixed OR different spaces - tell me!")