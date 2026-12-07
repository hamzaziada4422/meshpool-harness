import zipfile
from xml.etree import ElementTree as ET
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
z=zipfile.ZipFile('Oriental_Weavers_DCF.xlsx')
wb=ET.fromstring(z.read('xl/workbook.xml'))
dn=wb.find(NS+'definedNames')
if dn is None:
    print('NO DEFINED NAMES')
else:
    for d in dn:
        print(d.get('name'),'=',d.text)
