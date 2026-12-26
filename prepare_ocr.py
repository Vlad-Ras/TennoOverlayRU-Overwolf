"""Install local OCR models in the project only. Verify before replacing."""
from hashlib import sha256
from pathlib import Path
import subprocess
import os
import urllib.request

MODELS = {
    "rus":"E16E5E036CCE1D9EC2B00063CF8B54472625B9E14D893A169E2B0DEDEB4DF225",
    "eng":"7D4322BD2A7749724879683FC3912CB542F19906C83BCC1A52132556427170B2"
}

def prepare():
    folder = Path(__file__).resolve().parent/"tessdata"
    folder.mkdir(exist_ok=True)
    for code, expected in MODELS.items():
        dest=folder/(code+".traineddata")
        if dest.exists() and sha256(dest.read_bytes()).hexdigest().upper()==expected:
            continue
        url="https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"+dest.name
        if os.name=="nt":
            raw=subprocess.check_output([str(Path(os.environ["SystemRoot"])/"System32"/"curl.exe"),
                                         "-q","-fsSL","--proto","=https","-m","60",url])
        else:
            with urllib.request.urlopen(url,timeout=60) as response:
                raw=response.read()
        if sha256(raw).hexdigest().upper()!=expected:
            raise RuntimeError("Model checksum failed: "+dest.name)
        dest.write_bytes(raw)

if __name__=="__main__":
    prepare()
