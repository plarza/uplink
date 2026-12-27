"""On PYTHONPATH with KEEP=folder: keep the lossless picture behind every AVIF that Pillow writes."""
import os

if os.environ.get('KEEP'):
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image:
        import hashlib
        import io
        folder = os.environ['KEEP']
        os.makedirs(folder, exist_ok=True)
        plain = Image.Image.save

        def save(self, fp, format=None, **options):
            plain(self, fp, format, **options)
            if not isinstance(fp, (str, os.PathLike)) or not str(fp).lower().endswith('.avif'): return
            with open(fp, 'rb') as f: coded = f.read()
            png = io.BytesIO()
            plain(self, png, 'PNG', compress_level=1)
            name = hashlib.sha256(png.getvalue()).hexdigest()
            path = f'{folder}/{name}.png'
            if not os.path.exists(path):
                part = f'{folder}/.{os.getpid()}.part'
                with open(part, 'wb') as f: f.write(png.getvalue())
                os.replace(part, path)
            with open(f'{folder}/{hashlib.sha256(coded).hexdigest()}.is', 'w') as f: f.write(name)

        Image.Image.save = save
