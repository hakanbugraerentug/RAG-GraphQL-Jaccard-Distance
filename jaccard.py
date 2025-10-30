# pip install graphql-core>=3
from graphql import parse, visit
from collections import Counter

PAG_KEYS = {"first","last","offset","limit","order","orderBy","sort","after","before"}

def jaccard(a, b):
    a, b = set(a), set(b)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)

def extract_fingerprint(query_str):
    ast = parse(query_str)

    fp = {
        "op_type": None,
        "root_fields": set(),
        "paths": set(),
        "arg_keys": set(),
        "vars": set(),
        "directives": set(),
        "literal_keys": set(),  # sabit argümanlara dair anahtarlar (opsiyonel kullan)
    }

    path_stack = []

    def on_field(node, *_):
        # alan adı
        name = node.name.value
        path_stack.append(name)

        # kök alan mı?
        if len(path_stack) == 1:
            fp["root_fields"].add(name)

        # argüman adları
        if node.arguments:
            for arg in node.arguments:
                fp["arg_keys"].add(".".join(path_stack) + f":arg:{arg.name.value}")
                # değişken mi literal mi?
                val = arg.value
                if val.kind == "variable":
                    fp["vars"].add(val.name.value)
                else:
                    # literal ise sadece anahtarını not etmek çoğu zaman yeter
                    fp["literal_keys"].add(".".join(path_stack) + f":litkey:{arg.name.value}")

        # directive’ler
        if node.directives:
            for d in node.directives:
                fp["directives"].add(d.name.value)

        # seçim seti varsa path’i ekle (yapısal iz)
        fp["paths"].add(".".join(path_stack))

    def leave_field(node, *_):
        path_stack.pop()

    def on_op(node, *_):
        fp["op_type"] = node.operation

    visit(ast, {
        "OperationDefinition": {"enter": on_op},
        "Field": {"enter": on_field, "leave": leave_field},
    })
    return fp

def distance(q1, q2):
    f1, f2 = extract_fingerprint(q1), extract_fingerprint(q2)

    d_paths  = 1 - jaccard(f1["paths"],       f2["paths"])
    d_args   = 1 - jaccard(f1["arg_keys"],    f2["arg_keys"])
    d_vars   = 1 - jaccard(f1["vars"],        f2["vars"])
    d_roots  = 1 - jaccard(f1["root_fields"], f2["root_fields"])
    d_direct = 1 - jaccard(f1["directives"],  f2["directives"])
    d_ops    = 0.0 if f1["op_type"] == f2["op_type"] else 1.0

    # Yalnızca pagination/sort farkıysa arg/path cezalarını yumuşat
    def only_pagination_diff(keys1, keys2):
        # arg key’leri path ile isimlendirilmiş; sadece isim kısmına bakmak için son segmenti ayır
        def argname(k):  # "...:arg:<name>"
            return k.split(":arg:")[-1]
        names1 = {argname(k) for k in keys1 if ":arg:" in k}
        names2 = {argname(k) for k in keys2 if ":arg:" in k}
        diff = (names1 ^ names2)
        return len(diff) > 0 and all(x in PAG_KEYS for x in diff)

    if only_pagination_diff(f1["arg_keys"], f2["arg_keys"]):
        d_args *= 0.5
        d_paths *= 0.8  # paths çok benzer olacağı için hafiflet

    # Ağırlıklı toplam
    w = {
        "paths": 0.35, "args": 0.20, "vars": 0.15,
        "roots": 0.10, "ops": 0.10, "direct": 0.10
    }
    dist = (w["paths"]*d_paths + w["args"]*d_args + w["vars"]*d_vars +
            w["roots"]*d_roots + w["ops"]*d_ops + w["direct"]*d_direct)
    return round(dist, 4)
