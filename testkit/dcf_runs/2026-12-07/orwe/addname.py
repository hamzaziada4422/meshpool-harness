import zipfile, os, re
src='Oriental_Weavers_DCF.xlsx'
zin=zipfile.ZipFile(src)
out=src+'.tmp'
zout=zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED)
for item in zin.infolist():
    data=zin.read(item.filename)
    if item.filename=='xl/workbook.xml':
        s=data.decode('utf-8')
        if 'name="size_premium"' not in s:
            s=s.replace('</definedNames>', '<definedName name="size_premium">Assumptions!$B$19</definedName></definedNames>')
        data=s.encode('utf-8')
    if item.filename.startswith('xl/worksheets/sheet'):
        s=data.decode('utf-8')
        s=s.replace('WACC!C8','WACC!C8')
        data=s.encode('utf-8')
    zout.writestr(item,data)
zout.close(); zin.close(); os.replace(out,src)
print('added')
