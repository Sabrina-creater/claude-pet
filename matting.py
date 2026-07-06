"""matting.py — 本地 AI 抠图:照片/视频 → 带透明通道的动画 WebP,喂给动画宠物的活动槽。

不排队、不联网:
  抠主体  Vision 框架 VNGenerateForegroundInstanceMaskRequest(与系统"提取主体"同源,
          Apple 芯片硬件加速,macOS 14+)
  视频抽帧 AVFoundation AVAssetImageGenerator(系统硬解,mp4/mov/HEVC/iPhone 视频都认;
          webm 不在此列,走原来的浏览器端色键路径)
  合成    Pillow → 动画 WebP(有损+完整 alpha,JS 端 ImageDecoder 直接解)

失败语义:所有函数不抛异常,返回 None/False;调用方退回"原样拷贝 + JS 色键"老路径。
"""
import io
from pathlib import Path

try:
    import Quartz
    import Vision
    import AVFoundation
    import CoreMedia
    from Foundation import NSURL, NSIndexSet
    from PIL import Image
    _OK = True
except ImportError:      # 依赖缺失(极简环境):功能整体退化为不可用
    _OK = False

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".bmp"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v"}          # AVFoundation 能硬解的;webm 不进抠图管线
MAX_FRAMES = 32
SAMPLE_FPS = 10.0
MAX_DIM = 512


def available():
    """Vision 主体抠图是否可用(依赖齐 + macOS 14+ 的 API 存在)。"""
    return _OK and hasattr(Vision, "VNGenerateForegroundInstanceMaskRequest")


def _cg_to_pil(cg):
    """CGImage → PIL.Image(经内存 PNG,省去手撕像素格式)。"""
    data = Quartz.CFDataCreateMutable(None, 0)
    dest = Quartz.CGImageDestinationCreateWithData(data, "public.png", 1, None)
    if dest is None:
        return None
    Quartz.CGImageDestinationAddImage(dest, cg, None)
    if not Quartz.CGImageDestinationFinalize(dest):
        return None
    return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


def _ci_to_cg(ci, ctx=None):
    """CIImage → CGImage,顺带把 extent 原点归零(旋转/变换后原点常不在 0,0)。"""
    e = ci.extent()
    if e.origin.x or e.origin.y:
        ci = ci.imageByApplyingTransform_(
            Quartz.CGAffineTransformMakeTranslation(-e.origin.x, -e.origin.y))
    ctx = ctx or Quartz.CIContext.contextWithOptions_(None)
    return ctx.createCGImage_fromRect_(ci, ci.extent())


def _photo_cgimage(path):
    """读照片,并按 EXIF Orientation 摆正——iPhone 竖拍的 jpg/heic 像素是"躺"着存的,
    显示方向记在元数据里;不应用的话抠出来的图会转 90°/180°。"""
    src = Quartz.CGImageSourceCreateWithURL(
        NSURL.fileURLWithPath_(str(path)), None)
    if src is None:
        return None
    cg = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    if cg is None:
        return None
    try:
        props = Quartz.CGImageSourceCopyPropertiesAtIndex(src, 0, None) or {}
        orient = int(props.get(Quartz.kCGImagePropertyOrientation, 1) or 1)
    except Exception:
        orient = 1
    if orient == 1:
        return cg
    ci = Quartz.CIImage.imageWithCGImage_(cg).imageByApplyingOrientation_(orient)
    return _ci_to_cg(ci) or cg


def _video_cgimages(path, max_frames=MAX_FRAMES, fps=SAMPLE_FPS):
    """按 fps 均匀抽帧,最多 max_frames 张。返回 [CGImage]。
    注意不能用 AVAssetImageGenerator.copyCGImageAtTime(pyobjc 缺它的返回值元数据,
    只能拿到裸指针),改走 AVAssetReader → CVPixelBuffer → CIImage → CGImage,全程有桥。"""
    asset = AVFoundation.AVURLAsset.assetWithURL_(NSURL.fileURLWithPath_(str(path)))
    dur = asset.duration()
    seconds = dur.value / dur.timescale if dur.timescale else 0
    tracks = asset.tracksWithMediaType_(AVFoundation.AVMediaTypeVideo)
    if seconds <= 0 or not tracks:
        return []
    track = tracks[0]
    reader, err = AVFoundation.AVAssetReader.alloc().initWithAsset_error_(asset, None)
    if reader is None:
        return []
    out = AVFoundation.AVAssetReaderTrackOutput.alloc().initWithTrack_outputSettings_(
        track, {Quartz.kCVPixelBufferPixelFormatTypeKey: Quartz.kCVPixelFormatType_32BGRA})
    reader.addOutput_(out)
    if not reader.startReading():
        return []
    native_fps = float(track.nominalFrameRate() or 30.0)
    want = max(1, min(max_frames, int(seconds * fps)))
    stride = max(1, round(seconds * native_fps / want))
    # 竖拍视频的旋转不在像素里,在 track.preferredTransform:不应用会躺倒 90°
    pt = track.preferredTransform()
    upright = not Quartz.CGAffineTransformIsIdentity(pt)
    ctx = Quartz.CIContext.contextWithOptions_(None)
    cgs, i = [], 0
    while len(cgs) < want:
        sbuf = out.copyNextSampleBuffer()
        if sbuf is None:
            break
        if i % stride == 0:
            pb = CoreMedia.CMSampleBufferGetImageBuffer(sbuf)
            if pb is not None:
                ci = Quartz.CIImage.imageWithCVPixelBuffer_(pb)
                if upright:
                    ci = ci.imageByApplyingTransform_(pt)
                    e = ci.extent()
                    ci = ci.imageByApplyingTransform_(
                        Quartz.CGAffineTransformMakeTranslation(-e.origin.x, -e.origin.y))
                w, h = ci.extent().size.width, ci.extent().size.height
                k = min(1.0, 720.0 / max(w, h, 1))     # 早期降采样,4K 视频省内存/提速
                if k < 1.0:
                    ci = ci.imageByApplyingTransform_(
                        Quartz.CGAffineTransformMakeScale(k, k))
                # 立刻烙成 CGImage:CVPixelBuffer 归解码池所有,出循环就可能被复用
                cg = _ci_to_cg(ci, ctx)
                if cg is not None:
                    cgs.append(cg)
        i += 1
    reader.cancelReading()
    return cgs


def _mask_subject(cg):
    """Vision 提取主体 → 只含前景的 RGBA PIL 图;没识别出主体返回 None。
    多实例时只保留面积最大的那只:防止个别帧把道具(竹子/玩具)单独识别成实例,
    让主体包围盒暴涨、动画忽大忽小。"""
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None)
    req = Vision.VNGenerateForegroundInstanceMaskRequest.alloc().init()
    ok, err = handler.performRequests_error_([req], None)
    if not ok or not req.results():
        return None
    obs = req.results()[0]
    inst = obs.allInstances()
    if inst.count() > 1:
        try:
            # instanceMask:低分辨率 UInt8 buffer,像素值 = 实例编号(0=背景)
            mimg = _ci_to_cg(Quartz.CIImage.imageWithCVPixelBuffer_(obs.instanceMask()))
            hist = _cg_to_pil(mimg).convert("L").histogram()
            best = max(range(1, inst.count() + 1),
                       key=lambda i: hist[i] if i < len(hist) else 0)
            inst = NSIndexSet.indexSetWithIndex_(best)
        except Exception:
            pass                              # 选不出来就保留全部实例
    # 用 Vision 的软掩码直出:地板反光/倒影会随主体一起保留 —— 特意如此,
    # 实际观感更真实(用户验收结论);曾试过置信度曲线裁掉倒影,已回退
    buf, err = obs.generateMaskedImageOfInstances_fromRequestHandler_croppedToInstancesExtent_error_(
        inst, handler, False, None)
    if buf is None:
        return None
    out = _ci_to_cg(Quartz.CIImage.imageWithCVPixelBuffer_(buf))
    if out is None:
        return None
    return _cg_to_pil(out)


def _stabilize(frames, pad=0.04):
    """逐帧把主体归一化:按各自 alpha 包围盒裁出 → 缩放到统一高度(各帧中位数)→
    底边居中对齐。源视频有镜头切换/推拉(纪录片素材很常见)时,宠物不再忽大忽小;
    渲染端本来就按底对齐画,和这里的锚点天然一致。"""
    info = [(f, f.getchannel("A").getbbox()) for f in frames]
    info = [(f, b) for f, b in info if b]
    if len(info) < 2:
        return frames
    hs = sorted(b[3] - b[1] for _, b in info)
    H = max(2, hs[len(hs) // 2])              # 目标主体高度 = 中位数
    scaled = []
    for f, b in info:
        crop = f.crop(b)
        s = max(0.3, min(3.0, H / max(1, crop.size[1])))   # 离谱比例掐掉,防坏帧
        scaled.append(crop.resize((max(2, round(crop.size[0] * s)), H),
                                  Image.LANCZOS))
    W = max(im.size[0] for im in scaled)
    px, py = max(2, int(W * pad)), max(2, int(H * pad))
    cw, ch = W + 2 * px, H + 2 * py
    out = []
    for im in scaled:
        c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        c.paste(im, ((cw - im.size[0]) // 2, ch - py - im.size[1]), im)
        out.append(c)
    return out


def _crop_resize(frames, max_dim=MAX_DIM, pad=0.04):
    """按全部帧的 alpha 并集包围盒裁剪(各帧同框,动画不抖),再缩到 max_dim 内。"""
    boxes = [f.getchannel("A").getbbox() for f in frames]
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    l = min(b[0] for b in boxes); t = min(b[1] for b in boxes)
    r = max(b[2] for b in boxes); btm = max(b[3] for b in boxes)
    w, h = frames[0].size
    px, py = int((r - l) * pad), int((btm - t) * pad)
    box = (max(0, l - px), max(0, t - py), min(w, r + px), min(h, btm + py))
    out = []
    for f in frames:
        f = f.crop(box)
        k = min(1.0, max_dim / max(f.size))
        if k < 1.0:
            f = f.resize((max(2, int(f.size[0] * k)), max(2, int(f.size[1] * k))),
                         Image.LANCZOS)
        out.append(f)
    return out


def process_media(src, dst, progress=None):
    """照片/视频 → 抠好主体的 WebP(视频为动画 WebP)。成功返回 True。
    progress(done, total) 可选回调(在调用线程里调)。"""
    if not available():
        return False
    src, dst = Path(src), Path(dst)
    ext = src.suffix.lower()
    try:
        if ext in VIDEO_EXTS:
            cgs = _video_cgimages(src)
        elif ext in PHOTO_EXTS:
            cg = _photo_cgimage(src)
            cgs = [cg] if cg is not None else []
        else:
            return False
        if not cgs:
            return False
        frames = []
        for i, cg in enumerate(cgs):
            f = _mask_subject(cg)
            if f is not None:
                frames.append(f)
            if progress:
                progress(i + 1, len(cgs))
        if not frames or len(frames) < max(1, len(cgs) // 2):
            return False        # 大半帧都认不出主体:素材不合适,别硬出结果
        if len(frames) > 1:
            frames = _stabilize(frames)     # 视频:逐帧主体大小归一,防镜头推拉/切换
        frames = _crop_resize(frames)
        if not frames:
            return False
        frames[0].save(dst, format="WEBP", save_all=True,
                       append_images=frames[1:],
                       duration=int(1000 / SAMPLE_FPS), loop=0,
                       quality=88, method=4)
        return True
    except Exception:
        try:
            dst.unlink(missing_ok=True)     # 别留半截文件
        except OSError:
            pass
        return False


def rotate_media(src, dst, quarter_turns=1):
    """把已导入的槽位素材顺时针转 90°×n,重编码为动画 WebP(手动摆正用)。
    PIL 能读的都行(webp/gif/png/apng/jpg);webm 不行,调用方拦。"""
    if not _OK:
        return False
    src, dst = Path(src), Path(dst)
    try:
        im = Image.open(src)
        n = getattr(im, "n_frames", 1)
        frames, durs = [], []
        for i in range(n):
            im.seek(i)
            durs.append(int(im.info.get("duration", 100)) or 100)
            frames.append(im.convert("RGBA").rotate(-90 * quarter_turns, expand=True))
        frames[0].save(dst, format="WEBP", save_all=True,
                       append_images=frames[1:],
                       duration=durs if len(durs) > 1 else durs[0], loop=0,
                       quality=88, method=4)
        return True
    except Exception:
        try:
            dst.unlink(missing_ok=True)
        except OSError:
            pass
        return False


if __name__ == "__main__":      # 独立自测:python matting.py in.jpg out.webp
    import sys
    ok = process_media(sys.argv[1], sys.argv[2],
                       progress=lambda d, t: print(f"  {d}/{t}", flush=True))
    print("OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)
