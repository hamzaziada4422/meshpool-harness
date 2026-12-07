import zipfile, shutil, re, os
src='Oriental_Weavers_DCF.xlsx'
z=zipfile.ZipFile(src)
names=z.namelist()
# we will rewrite sheet XML in place, replacing WACC!B20 -> WACC!C19 and WACC!$B$20 -> WACC!$C$19
import tempfile
out=src+'.tmp'
zin=zipfile.ZipFile(src)
zout=zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED)
for item in zin.infolist():
    data=zin.read(item.filename)
    if item.filename.startswith('xl/worksheets/sheet'):
        s=data.decode('utf-8')
        s=s.replace('WACC!$B$20','WACC!$C$19').replace('WACC!B20','WACC!C19')
        data=s.encode('utf-8')
    zout.writestr(item, data)
zout.close(); zin.close()
os.replace(out, src)
print('done')
