p='index.html';s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(a,s.count(a)); s=s.replace(a,b)
R("585","690",3)
R("const O=[-700,900],Ri=1150,Ro=1350;","const O=[-900,900],Ri=1150,Ro=1350;")
R("const k=0.42, d=Math.max(0,ph0-ph);","const k=0.30, d=Math.max(0,ph0-ph);")
R("const bx=120;","const bx=540;")
R("const XS={ya:800,yr:1110,xL:300,xR:780,Rn:310,k:0.30,ff:75,tw:140};","const XS={ya:875,yr:1110,xL:260,xR:820,Rn:235,k:0.30,ff:75,tw:140};")
R("""  // web recess hint
  c.fillStyle='rgba(40,44,48,0.18)';const wx=side<0?uo+28:-(ff-30);rrect(c,Math.min(wx,wx+(side<0?1:-1)*1),-r0*0.78,62,r0*1.56,20);c.fill();
  // hub boss
  c.fillStyle='#7A8188';rrect(c,-(tw/2)-6+ (side<0?(ff-tw/2-ff/2+5):-(ff-tw/2-ff/2+5)) ,-78,tw+12,156,14);c.fill();""",
"""  // hub boss
  const hc=side<0?(ff-tw/2):-(ff-tw/2);const gh=c.createLinearGradient(hc-tw/2,0,hc+tw/2,0);gh.addColorStop(0,'#5A6168');gh.addColorStop(0.5,'#9EA5AB');gh.addColorStop(1,'#5A6168');
  c.fillStyle=gh;rrect(c,hc-tw/2-10,-66,tw+20,132,16);c.fill();c.strokeStyle='rgba(28,31,34,0.45)';c.lineWidth=2;c.stroke();""")
R("const zs=lerp(1,1.85,z), zx=lerp(540,800,z), zy=lerp(900,1080,z);","const zs=lerp(1,2.0,z), zx=lerp(540,830,z), zy=lerp(900,1070,z);")
R("c.fillStyle='#8E7D69';rrect(c,110,yr+152,860,46,8);c.fill();","c.fillStyle='#8E7D69';rrect(c,90,yr+152,900,46,8);c.fill();")
R("""    c.translate(540,330);c.strokeStyle=INK;c.lineWidth=6;c.lineCap='round';
    c.beginPath();c.arc(-330,90,330,-0.62,0.0);c.stroke();c.beginPath();c.arc(-330,90,400,-0.55,0.0);c.stroke();
    c.fillStyle=INK;c.font='700 34px IB';c.textAlign='left';c.textBaseline='middle';c.fillText('поворот',105,60);""",
"""    const Cc=[190,580];c.lineCap='round';
    c.strokeStyle='#D6CFC2';c.lineWidth=90;c.beginPath();c.arc(Cc[0],Cc[1],360,-1.12,-0.12);c.stroke();
    c.strokeStyle='#6E747A';c.lineWidth=7;[330,390].forEach(r=>{c.beginPath();c.arc(Cc[0],Cc[1],r,-1.12,-0.12);c.stroke();});
    const ea=-1.22,ex=Cc[0]+360*Math.cos(ea),ey=Cc[1]+360*Math.sin(ea);c.save();c.translate(ex,ey);c.rotate(ea-Math.PI/2);c.fillStyle=INK;c.beginPath();c.moveTo(0,-26);c.lineTo(22,14);c.lineTo(-22,14);c.closePath();c.fill();c.restore();
    c.fillStyle=INK;c.font='700 36px IB';c.textAlign='left';c.textBaseline='middle';c.fillText('поворот',600,420);""")
R("const ay=560, ax=420+sa*60;","const ay=595, ax=430+sa*60;")
R("chip2(c,'Внешнее колесо','больший диаметр',790,420,aO,ORANGE);","chip2(c,'Внешнее колесо','больший диаметр',810,430,aO,ORANGE);")
R("chip2(c,'Внутреннее колесо','меньший диаметр',290,420,aI,TEAL);","chip2(c,'Внутреннее колесо','меньший диаметр',270,430,aI,TEAL);")
R("photo(c,IMG.wheels,lerp(2330,2420,u),lerp(1420,1470,u),lerp(1.0,1.14,u),lerp(0.02,-0.01,u));","photo(c,IMG.wheels,lerp(2300,2380,u),lerp(1400,1460,u),lerp(0.82,0.94,u),lerp(0.025,-0.005,u));")
R("wheelGlyph(c,330,1185,92,","wheelGlyph(c,300,1170,108,")
R("wheelGlyph(c,750,1185,92,","wheelGlyph(c,780,1170,108,")
open(p,'w').write(s)
