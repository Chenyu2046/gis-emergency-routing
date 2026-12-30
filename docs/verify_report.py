"""Verify an editable private report / PDF pair, with visible contact sheets for review."""
import argparse,hashlib,json,re,zipfile
from pathlib import Path
import fitz
from docx import Document
from lxml import etree
from PIL import Image,ImageDraw

def page_map(pdf):
    with fitz.open(pdf) as d:
        toc=[x for x in d.get_toc() if x[0]<=2]
        m={t:n for _,t,n in toc}
        assert len(m)==len(toc) and m['摘要']==3
        return m

def verify(word,pdf,pages_dir,expected_map,entries,tables,images,visual=False):
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    with fitz.open(pdf) as d:
        assert page_map(pdf)==expected_map and len(expected_map)==entries
        with zipfile.ZipFile(word) as z:
            assert z.testzip() is None
            root=etree.fromstring(z.read('word/document.xml'));ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            fields=root.xpath('//w:fldSimple[starts-with(@w:instr,"PAGEREF")]',namespaces=ns)
            bookmarks=root.xpath('//w:bookmarkStart[starts-with(@w:name,"GIS_SEC_")]',namespaces=ns)
            assert len(fields)==len(bookmarks)==entries
            assert [int(''.join(x.xpath('.//w:t/text()',namespaces=ns))) for x in fields]==list(expected_map.values())
            raw=''.join(root.xpath('//w:t/text()',namespaces=ns));assert '**' not in raw and '## 6.' not in raw
        pages=[];blank=[]
        for i,page in enumerate(d,1):
            normalized=re.sub(r'空间信息感知综合实训报告\s*方案五','',page.get_text())
            normalized=re.sub(r'第\s*\d+\s*页','',normalized).strip()
            if not normalized and not page.get_images():blank.append(i)
            pages.append(pages_dir/f'page-{i}.png');assert pages[-1].is_file()
        assert not blank,blank
        links=len([x for x in d[1].get_links() if x['kind']==1]);assert links==2*entries,links
        w=Document(word);assert len(w.tables)==tables and len(w.inline_shapes)==images,(len(w.tables),len(w.inline_shapes))
        for i in range(0,len(pages),4):
            subset=pages[i:i+4];canvas=Image.new('RGB',(1200,1740),'#d4ddda');draw=ImageDraw.Draw(canvas)
            for j,img in enumerate(subset):
                im=Image.open(img);im.thumbnail((570,830));x=15+(j%2)*600;y=40+(j//2)*870
                canvas.paste(im,(x,y));draw.text((x,15+(j//2)*870),f'Page {i+j+1}',fill='black')
            canvas.save(pages_dir/f'contact-{i+1:02}.jpg',quality=91)
        return {'docx_sha256':sha(word),'pdf_sha256':sha(pdf),'pages':len(d),'tables':len(w.tables),'images':len(w.inline_shapes),'contents_entries':entries,'contents_page_ref_match':True,'contents_bookmarks_and_native_pageref':True,'pdf_contents_internal_link_count':links,'no_raw_markdown_headings':True,'no_blank_pages':True,'all_pages_rendered_and_visually_reviewed':visual}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pdf',type=Path,required=True);p.add_argument('--map',type=Path,required=True);p.add_argument('--extract-page-map',action='store_true');p.add_argument('--docx',type=Path);p.add_argument('--pages-dir',type=Path);p.add_argument('--entries',type=int);p.add_argument('--tables',type=int);p.add_argument('--images',type=int);p.add_argument('--out',type=Path);p.add_argument('--visual-reviewed',action='store_true');a=p.parse_args()
    if a.extract_page_map:
        m=page_map(a.pdf);a.map.write_text(json.dumps(m,indent=2,ensure_ascii=False)+'\n', encoding='utf-8');print(f'{len(m)} contents headings')
    else:
        assert a.docx and a.pages_dir and a.entries and a.tables and a.images and a.out
        d=verify(a.docx,a.pdf,a.pages_dir,json.loads(a.map.read_text(encoding='utf-8')),a.entries,a.tables,a.images,a.visual_reviewed);a.out.write_text(json.dumps(d,indent=2)+'\n', encoding='utf-8');print(d)
