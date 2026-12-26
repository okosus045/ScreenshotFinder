#!/usr/bin/env python3
"""Generate synthetic screenshot archive. No real data or external assets."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont


def generate(root):
    root=Path(root);root.mkdir(exist_ok=True,parents=True)
    pages=[('capture-001.png','Router configuration',['Gateway diagnostics','Check the connection status','Restart schedule: example only']),('capture-002.png','Shopping notes',['Apples, milk, bread','Remember a reusable bag','Example list for testing']),('capture-003.png','Travel checklist',['Mountain trail map','Water bottle and warm jacket','Sample itinerary only'])]
    try:font=ImageFont.truetype('DejaVuSans.ttf',35);title=ImageFont.truetype('DejaVuSans.ttf',46)
    except OSError:font=ImageFont.load_default(size=34);title=ImageFont.load_default(size=42)
    for name,heading,lines in pages:
        im=Image.new('RGB',(960,440),'white');d=ImageDraw.Draw(im)
        d.rectangle((0,0,960,90),fill='#243847');d.text((24,16),heading,fill='white',font=title)
        for i,line in enumerate(lines):
            d.text((40,125+i*90),line,fill='#192e38',font=font)
        im.save(root/name)

if __name__=='__main__':generate(Path(__file__).parent/'screenshots')
