import zipfile, re
from xml.etree import ElementTree as ET
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
z=zipfile.ZipFile('Oriental_Weavers_DCF.xlsx')
wb=ET.fromstring(z.read('xl/workbook.xml'))
rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
rmap={x.get('Id'):x.get('Target') for x in rels}
sheets=[(s.get('name'), rmap[s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')]) for s in wb.find(NS+'sheets')]
for nm,tgt in sheets:
    if nm in ('WACC','Terminal Value','Sensitivity','Summary','Valuation'):
        sh=ET.fromstring(z.read('xl/'+tgt.lstrip('/')))
        print('=====',nm)
        for row in sh.iter(NS+'row'):
            for c in row.findall(NS+'c'):
                f=c.find(NS+'f')
                if f is not None and f.text and 'WACC!' in f.text:
                    print(c.get('r'), f.text[:150])
