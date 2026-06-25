"""Quick test for V4"""
import sys
import os
logfile = open(r'c:\焊缝\seam_detection\cv\test_log.txt', 'w')

def log(msg):
    logfile.write(msg + '\n')
    logfile.flush()

log("1. starting")
sys.path.insert(0, r'c:\焊缝\seam_detection\cv')
log("2. path ok")

try:
    import cv2
    log(f"3. cv2 ok: {cv2.__version__}")
except Exception as e:
    log(f"IMPORT cv2 ERROR: {e}")
    logfile.close()
    sys.exit(1)

try:
    import numpy as np
    log(f"4. numpy ok: {np.__version__}")
except Exception as e:
    log(f"IMPORT numpy ERROR: {e}")
    logfile.close()
    sys.exit(1)

try:
    from skimage.morphology import skeletonize
    log("5. skimage ok")
except Exception as e:
    log(f"IMPORT skimage ERROR: {e}")

try:
    from scipy.interpolate import splprep, splev
    log("6. scipy ok")
except Exception as e:
    log(f"IMPORT scipy ERROR: {e}")

try:
    from seam_detector_v4 import SeamDetectorV4, imread_unicode
    log("7. seam_detector_v4 ok")
except Exception as e:
    import traceback
    log(f"IMPORT seam_detector_v4 ERROR: {e}")
    traceback.print_exc(file=logfile)
    logfile.close()
    sys.exit(1)

from pathlib import Path
log("8. all imports done")

test_dir = Path(r'C:\焊缝yolo\testimage')
exts = {'.jpg', '.png'}
imgs = sorted([p for p in test_dir.iterdir() if p.suffix.lower() in exts])[:5]
log(f"9. found {len(imgs)} images: {[p.name for p in imgs]}")

det = SeamDetectorV4()
log("10. detector created")

for p in imgs:
    img = imread_unicode(str(p))
    log(f'read {p.name}: {img.shape if img is not None else "FAIL"}')
    if img is None:
        continue
    try:
        vis, r = det.detect_and_visualize(img)
        log(f'  method={r.get("method")} mask={int(r["mask"].sum())} cl={len(r["centerline"])}')
    except Exception as e:
        import traceback
        log(f'  ERROR: {e}')
        traceback.print_exc(file=logfile)

log("done")
logfile.close()
