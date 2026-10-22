# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

# Force collection of ALL dependencies for the heavy libraries
u_datas, u_binaries, u_hidden = collect_all('ultralytics')

a = Analysis(
    ['dashboard.py'],
    pathex=[],
    datas=[
        ('config.ini', '.'),
        ('confcustomer.ini', '.'),
        ('logo.ico', '.'),
        ('sme_logo.png', '.'),
        ('jabil_logo_transparent.png', '.'),
        ('defect_3d.png', '.'),
        ('train_3d.png', '.'),
        ('finetune_3d.png', '.'),
        ('errorCode.txt', '.'),
        ('defect_dataset.yaml', '.'),
        ('weights', 'weights'),
        ('cache', 'cache'),
        ('yolov8n-cls.pt', '.')
    ] + u_datas,
    binaries=u_binaries + [
        ('C:\\Windows\\System32\\msvcp140.dll', '.'),
        ('C:\\Windows\\System32\\vcruntime140.dll', '.'),
        ('C:\\Windows\\System32\\vcruntime140_1.dll', '.'),
        ('C:\\Windows\\System32\\vcomp140.dll', '.'),
        ('C:\\Windows\\System32\\concrt140.dll', '.')
    ],
    hiddenimports=['PyQt5', 'requests', 'urllib3', 'configparser', 'sympy', 'networkx', 'jinja2', 'fsspec', 'filelock', 'mpmath', 'modulefinder', 'PIL.ImageEnhance', 'PIL.ImageOps', 'PIL.Image', 'PIL.ImageFilter', 'PIL.ImageDraw', 'html.parser', 'torchgen', 'torchgen.api', 'torchgen.api.python', 'torchgen.model', 'torchgen.utils', 'pywinauto', 'win32gui', 'win32con', 'win32clipboard', 'comtypes'] + u_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'torchvision', 'torchaudio', 'tensorflow', 'tensorboard', 'keras', 'keras_core', 'tensorflow_estimator', 'onnx', 'onnxruntime', 'openvino', 'triton'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AI Vision',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['logo.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='AI Vision',
)

# --- POST BUILD STEP: Copy config files to root ---
import shutil
import os

dist_path = os.path.join('dist', 'AI Vision')
files_to_copy = ['config.ini', 'confcustomer.ini', 'errorCode.txt', 'defect_dataset.yaml']

# System DLLs to include for "no-install" deployment
system_dlls = [
    'C:\\Windows\\System32\\msvcp140.dll',
    'C:\\Windows\\System32\\vcruntime140.dll',
    'C:\\Windows\\System32\\vcruntime140_1.dll',
    'C:\\Windows\\System32\\vcomp140.dll',
    'C:\\Windows\\System32\\concrt140.dll'
]

print(f"Post-build: Copying files to {dist_path}...")
for f in files_to_copy:
    if os.path.exists(f):
        shutil.copy2(f, os.path.join(dist_path, f))
        print(f"  Copied: {f}")

for dll in system_dlls:
    if os.path.exists(dll):
        shutil.copy2(dll, os.path.join(dist_path, os.path.basename(dll)))
        print(f"  Copied DLL: {os.path.basename(dll)}")

# Copy weights folder to root if it exists
if os.path.exists('weights'):
    dest_weights = os.path.join(dist_path, 'weights')
    if os.path.exists(dest_weights):
        shutil.rmtree(dest_weights)
    shutil.copytree('weights', dest_weights)
    print("  Copied: weights folder")

# Ensure clean empty cache folders in dist root for local caching
cache_dist = os.path.join(dist_path, 'cache')
for sub in ['weights', 'summary', 'unknown_collection']:
    sub_path = os.path.join(cache_dist, sub)
    os.makedirs(sub_path, exist_ok=True)
    for itm in os.listdir(sub_path):
        if itm != '.gitkeep':
            p = os.path.join(sub_path, itm)
            if os.path.isfile(p):
                os.remove(p)
            elif os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
    print(f"  Created empty cache subfolder: {sub_path}")

# --- POST BUILD STEP: Bypass PyInstaller Hang by manually copying PyTorch ---
import glob
site_packages_dir = os.path.join('yolo_env', 'Lib', 'site-packages')
internal_dir = os.path.join(dist_path, '_internal')

for pkg in ['torch', 'torchvision', 'torchaudio', 'torchgen']:
    src_pkg = os.path.join(site_packages_dir, pkg)
    dest_pkg = os.path.join(internal_dir, pkg)
    if os.path.exists(src_pkg):
        if os.path.exists(dest_pkg):
            shutil.rmtree(dest_pkg)
        shutil.copytree(src_pkg, dest_pkg)
        print(f"  Manually Copied Heavy Package: {pkg}")
