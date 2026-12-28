from pathlib import Path
w=Path(__file__).parent
ns={'__file__':str(w/'build_design.py')}
exec(compile((w/'build_design.py').read_text('utf-8'),str(w/'build_design.py'),'exec'),ns)
exec(compile((w/'finish.py').read_text('utf-8'),str(w/'finish.py'),'exec'),ns)

