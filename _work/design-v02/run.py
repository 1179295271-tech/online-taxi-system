from pathlib import Path
w=Path(__file__).parent
ns={'__file__':str(w/'build.py')}
exec(compile((w/'build.py').read_text('utf8'),str(w/'build.py'),'exec'),ns)
exec(compile((w/'finish.py').read_text('utf8'),str(w/'finish.py'),'exec'),ns)

