p='index.html';s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(a,s.count(a)); s=s.replace(a,b)
R("""function sceneB2(c,t){
  paper(c);""","""function sceneB2(c,t){
  paper(c);const hz=lerp(1,1.045,es(P(t,10.2,11.8)));c.save();c.translate(540,880);c.scale(hz,hz);c.translate(-540,-880);""")
R("""  chip(c,'Одна ось — одна скорость',W/2,lerp(330,420,pb),eo(P(t,9.15,9.6)));
}""","""  c.restore();
  chip(c,'Одна ось — одна скорость',W/2,lerp(330,420,pb),eo(P(t,9.15,9.6)));
}""")
R("const drift=eio(P(t,15.6,29.8));","const drift=P(t,15.6,30.0);")
R("const zs=lerp(1,2.0,z), zx","const zs=lerp(1,2.0,z)*lerp(1.0,1.05,P(t,19.4,30.0)), zx")
R("const zu=eio(P(t,29.4,36.8));","const zu=P(t,29.4,36.9);")
open(p,'w').write(s)
