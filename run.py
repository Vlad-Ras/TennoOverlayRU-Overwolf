import os
import sys
from pathlib import Path

def self_test():
    from PIL import Image, ImageFont, ImageDraw
    from tenno_overlay.ocr import read_image
    from tenno_overlay.edition import load_edition
    from tenno_overlay.app import App
    import tkinter as tk
    import tempfile
    import traceback
    report=Path.cwd()/("self-test-"+load_edition()+".txt")
    try:
        with tempfile.TemporaryDirectory() as temp:
            os.environ["LOCALAPPDATA"]=temp
            im=Image.new("RGB",(820,115),"white")
            ImageDraw.Draw(im).text((15,18),"Мистический Пистольер",fill="black",
                                    font=ImageFont.truetype("arial.ttf",46))
            text=read_image(im)
            if "пистольер" not in text.casefold():
                raise RuntimeError(text)
            from unittest.mock import patch
            with patch.object(App,"_register_hotkeys"),patch.object(App,"_warm_catalog"), \
                 patch("tenno_overlay.finder.Finder.reload"),patch("tenno_overlay.collection_ui.CollectionPage.reload"):
                root=tk.Tk()
                root.withdraw()
                app=App(root)
                root.update()
                report.write_text(f"OK {app.edition} tabs={len(app.notebook.tabs())} OCR={text}",encoding="utf8")
                app.close()
    except Exception:
        report.write_text(traceback.format_exc(),encoding="utf8")
        raise

if __name__=="__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        from tenno_overlay.app import main
        main()
