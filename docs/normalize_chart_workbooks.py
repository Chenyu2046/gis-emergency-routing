"""Set edit-data workbook fonts to the same CJK typeface as the slides.
Only modifies embedded XLSX styles, checks the workbook cell values remain unchanged.
"""
from pathlib import Path
from copy import copy
import io,zipfile,argparse
from openpyxl import load_workbook

def normalize(src,dst):
    with zipfile.ZipFile(src) as z,zipfile.ZipFile(dst,'w') as out:
        count=0
        for part in z.infolist():
            b=z.read(part.filename)
            if part.filename.endswith('.xlsx') and '/charts/' in part.filename:
                wb=load_workbook(io.BytesIO(b));before=[list(ws.values) for ws in wb.worksheets]
                for ws in wb.worksheets:
                    for row in ws.iter_rows():
                        for cell in row:
                            if cell.value is not None:
                                f=copy(cell.font);f.name='Noto Sans CJK SC';f.scheme=None;cell.font=f
                stream=io.BytesIO();wb.save(stream);b=stream.getvalue()
                check=load_workbook(io.BytesIO(b));assert [list(ws.values) for ws in check.worksheets]==before;count+=1
            out.writestr(part,b)
    assert count==4,f'expected four native chart edit-data workbooks, found {count}'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('dest',type=Path);a=p.parse_args();normalize(a.source,a.dest)
