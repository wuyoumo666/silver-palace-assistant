"""将已保存的 1080p 实景放入不同窗口，模拟读屏，核对实际裁切结果。"""
from unittest.mock import patch
from PIL import Image
from preview_ui import create
import capture
from locator import Locator,BASE


def replay():
    loc = Locator(Image.open(BASE/'city.png'))
    source = Image.open('work/sample.webp').convert('RGB')
    reads = []

    def read(hwnd,pos,size,out,covers=()):
        x,y = pos
        reads.append((x,y,*size))
        return screen.crop((x,y,x+size[0],y+size[1])).resize(out)

    for w,h in [(1920,1080),(1280,720),(1280,800),(1600,1200),(2560,1080),
                (3440,1440),(3840,1080),(2560,1600)]:
        scale = min(w/1920,h/1080)
        size = round(1920*scale),round(1080*scale)
        for centered in (True,False):
            width,height = size if centered else (w,h)
            left,top = (w-width)//2,(h-height)//2
            screen = Image.new('RGB',(w,h)) if centered else source.resize((w,h))
            screen.paste(source.resize(size),(left,top))
            with patch.object(capture,'game',return_value=(42,w,h,scale)), \
                    patch.object(capture,'read_region',read):
                loc.last = None
                fix = loc.locate(capture.capture())
                assert fix and abs(fix.x-2019)<=1 and fix.y==727,(w,h,centered,fix)
                assert capture.hud_bounds(42,w,h)==(left,top,width,height)
                reads.clear()
                capture.capture(True)
                capture.capture(reward=True)
                parts = capture.task_regions([],True)
                assert [im.size for im in parts]==[(528,360),(760,380),(340,474),(325,218)]
                assert reads[0][:2]==(w//2+round(90*scale),h//2-round(61.2*scale))
                assert reads[1][0]==left+width-round(148.8*scale)
                assert reads[2][:2]==(left+round(10*scale),top+round(240*scale))
                assert reads[3][:2]==(round(w/2-380*scale),top+round(60*scale))
                assert reads[4][0]==left+round(width-404*scale)
                assert reads[5][:2]==(round(w/2+36*scale),round(h/2-88*scale))
                assert all(left<=x and top<=y and x+a<=left+width and y+b<=top+height
                           for x,y,a,b in reads)
                screen = Image.new('RGB',(w,h))
                assert loc.locate(capture.capture()) is None
                assert capture.hud_bounds(42,w,h)==(left,top,width,height)
    print('PASS 8 sizes x 2 layouts, map, prompt, reward, four OCR crops, hidden map')


def scaled_regions():
    # 用各区中心和两角作为标记，检查实际裁切内容，不能只比较输出尺寸。
    def read(hwnd,pos,size,out,covers):
        x,y = pos
        assert left<=x and top<=y and x+size[0]<=left+width and y+size[1]<=top+height
        assert covers==[(1,2,3,4)]
        return screen.crop((x,y,x+size[0],y+size[1])).resize(out)

    cases = 0
    for w,h in [(1280,800),(2560,1080),(3440,1440)]:
        scale = min(w/1920,h/1080)
        for centered in (False,True):
            left,top,width,height = capture.bounds(w,h,centered)
            key = (25,w,h)
            for pct in range(80,121):
                s = scale*pct/100
                screen = Image.new('L',(w,h))
                origins = [(10*s,240*s),(width/2-380*s,60*s),
                           (width-404*s,height/2-255*s),(width/2+36*s,height/2-88*s)]
                sizes = [(528,360),(760,380),(340,474),(325,218)]
                for i,((x,y),(a,b)) in enumerate(zip(origins,sizes),1):
                    for u,v in [(10,10),(a//2,b//2),(a-10,b-10)]:
                        cx,cy = left+round(x+u*s),top+round(y+v*s)
                        screen.paste(i*50,(cx-3,cy-3,cx+4,cy+4))
                with patch.multiple(capture,game=lambda:(25,w,h,scale),read_region=read,
                                    _centered=key if centered else None,_scale_key=key,_ratio=pct/100):
                    parts = capture.task_regions([(1,2,3,4)],True)
                assert [p.size for p in parts]==sizes
                for i,part in enumerate(parts,1):
                    a,b = part.size
                    for pos in [(10,10),(a//2,b//2),(a-10,b-10)]:
                        assert abs(part.getpixel(pos)-i*50)<10,(w,pct,i,pos)
                cases += 1
    for title,valid in [('silver PALACE',True),('白 银 之 城',True),('白银之城（国服）',True),
                        ('白银之城启动器',False),('SilverPalace Assistant',False)]:
        with patch.object(capture.gui,'GetWindowText',return_value=title), \
                patch.object(capture.gui,'GetClassName',return_value='UnrealWindow') as cls:
            assert capture.game_window(42)==valid
            cls.return_value = 'Notepad'
            assert not capture.game_window(42)
    print('PASS',cases,'scaled four-region crops and game window guard')


def offline():
    r,g,tmp = create()
    try:
        r.ui.chests()
        source = Image.open('work/sample.webp')
        for size in [(2560,1080),(1920,1200)]:
            image = Image.new('RGB',size)
            image.paste(source,((size[0]-1920)//2,(size[1]-1080)//2))
            file = tmp.name+'/sample.png'
            image.save(file)
            with patch.object(g['filedialog'],'askopenfilename',return_value=file), \
                    patch.object(g['messagebox'],'showwarning') as warning:
                r.from_image()
                warning.assert_not_called()
                assert (r.fix.x,r.fix.y)==(2019,727)
        g['capture'].assert_not_called()
        print('PASS manual import of letterbox and pillarbox images')
    finally:
        r.root.destroy()
        tmp.cleanup()


if __name__=='__main__':
    replay()
    scaled_regions()
    offline()
