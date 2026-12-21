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
    offline()
