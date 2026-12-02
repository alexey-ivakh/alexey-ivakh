p='index.html';s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(a,s.count(a)); s=s.replace(a,b)
R("wheelGlyph(c,300,1170,108,","wheelGlyph(c,870,640,100,")
R("wheelGlyph(c,780,1170,108,","wheelGlyph(c,870,1010,100,")
R("""    c.save();c.translate(W/2,oy);c.scale(s,s);c.translate(-cx,-cy);c.drawImage(img,0,0);c.restore();cam={cx,cy,s,rot:0,ox:W/2,oy};}""",
"""    const hw=(x1-x0)/2/s, hh=(y1-y0)/2/s; cx=clamp(cx,hw,img.width-hw); cy=clamp(cy,hh,img.height-hh);
    c.save();c.translate(W/2,oy);c.scale(s,s);c.translate(-cx,-cy);c.drawImage(img,0,0);c.restore();cam={cx,cy,s,rot:0,ox:W/2,oy};}""")
open(p,'w').write(s)
