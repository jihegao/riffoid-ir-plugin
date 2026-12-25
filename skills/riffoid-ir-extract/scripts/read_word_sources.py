#!/usr/bin/env python3
"""Read multiple DOCX files into a source-linked text inventory for an agent."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def paragraph_text(element):
    chunks = []
    def walk(e):
        if e.tag in (W+'del', W+'moveFrom'):
            return
        if e.tag == W+'t': chunks.append(e.text or '')
        elif e.tag == W+'tab': chunks.append('\t')
        elif e.tag in (W+'br', W+'cr'): chunks.append('\n')
        for child in e: walk(child)
    walk(element)
    return ''.join(chunks).strip()


def read_document(path, source_id):
    path = Path(path)
    if path.suffix.lower() != '.docx':
        raise ValueError(f'{path.name}: 仅支持 .docx；.doc 须先另存为 .docx')
    raw = path.read_bytes()
    source = {'id': source_id, 'name': path.name, 'path': str(path.resolve()),
              'sha256': hashlib.sha256(raw).hexdigest(), 'blocks': [], 'warnings': []}
    with ZipFile(path) as z:
        names = z.namelist()
        if 'word/document.xml' not in names:
            raise ValueError(f'{path.name}: 不是可读取的 DOCX 文件')
        parts = ['word/document.xml'] + sorted(n for n in names if re.fullmatch(r'word/(header\d+|footer\d+|footnotes|endnotes|comments)\.xml', n))
        for part in parts:
            tree = ET.fromstring(z.read(part))
            if any(e.tag in (W+'ins', W+'del', W+'moveFrom', W+'moveTo') for e in tree.iter()):
                source['warnings'].append(f'{part}: 含修订；正文保留插入并排除删除，须人工核对修订版本')
            if any(e.tag in (W+'drawing', W+'pict', W+'object') for e in tree.iter()):
                source['warnings'].append(f'{part}: 含图片、图形或嵌入对象，文本清单未识别其内容，须人工查看或 OCR')
            seq = 0
            def collect(parent, location=''):
                nonlocal seq
                table_number = 0
                for child in parent:
                    if child.tag in (W+'del', W+'moveFrom'):
                        continue
                    if child.tag == W+'p':
                        text = paragraph_text(child)
                        if text:
                            seq += 1
                            style = child.find('./'+W+'pPr/'+W+'pStyle')
                            source['blocks'].append({'id': f'{source_id}:{part}:p{seq}', 'part': part,
                                'paragraph': seq, 'location': location or '正文段落',
                                'style': style.get(W+'val') if style is not None else None, 'text': text})
                    elif child.tag == W+'tbl':
                        table_number += 1
                        # Row/column indices are trustworthy only for simple,
                        # unmerged tables with no skipped grid columns.
                        unsafe = any(e.tag in (W+'gridSpan', W+'vMerge', W+'hMerge', W+'gridBefore', W+'gridAfter') for e in child.iter())
                        for ri, row in enumerate(child.findall(W+'tr'), 1):
                            for ci, cell in enumerate(row.findall(W+'tc'), 1):
                                before = len(source['blocks'])
                                collect(cell, f'{location}/表{table_number}行{ri}列{ci}')
                                for block in source['blocks'][before:]:
                                    if block['location'] == f'{location}/表{table_number}行{ri}列{ci}':
                                        block['simple_table'] = not unsafe
                    else:
                        collect(child, location)
            collect(tree)
        if any(n.startswith('word/media/') for n in names) and not any('图片' in w for w in source['warnings']):
            source['warnings'].append('文档含媒体文件，须人工确认其中是否包含需求信息')
        if not source['blocks']:
            source['warnings'].append('没有提取到可用文本；不可据此认定文档中没有需求，须检查内容和图片')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs', nargs='+', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        paths = [p.resolve() for p in args.inputs]
        if len(set(paths)) != len(paths): raise ValueError('输入文件重复，请去重')
        if args.output.resolve() in paths: raise ValueError('输出不能覆盖输入文档')
        result = {'format': 'word-source-inventory/v1', 'sources': [read_document(p, f'doc-{i+1}') for i, p in enumerate(paths)]}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        print(f'已读取 {len(paths)} 个 Word 文档；内容需要 agent 按字段分析。')
    except (OSError, ValueError, BadZipFile, ET.ParseError) as e:
        print(f'读取失败：{e}', file=sys.stderr); return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
