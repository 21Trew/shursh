"""Decode and normalize an administrator-supplied payment QR without network access."""
import io
from server import ApiError, decode_image
from cloud.support import valid_public_url

SIZE = 768
MAX_PNG = 1_500_000


def normalize(data):
    from PIL import Image, ImageOps
    import zxingcpp
    try:
        if not isinstance(data,str) or len(data)>2_000_100:
            raise ValueError()
        decoded=decode_image(data)
        if not decoded:
            raise ValueError()
        raw,ext=decoded
        with Image.open(io.BytesIO(raw)) as im:
            w,h=im.size
            if im.format!={'png':'PNG','jpg':'JPEG','webp':'WEBP'}[ext] or getattr(im,'n_frames',1)!=1:
                raise ValueError()
            if min(w,h)<120 or max(w,h)>2048 or min(w,h)/max(w,h)<.85:
                raise ValueError()
            rgba=ImageOps.exif_transpose(im).convert('RGBA')
        white=Image.new('RGBA',rgba.size,'white')
        white.alpha_composite(rgba)
        image=white.convert('RGB')
        side=max(image.size)
        pad=max(12,round(side*.12))
        canvas=Image.new('RGB',(side+2*pad,side+2*pad),'white')
        canvas.paste(image,(pad+(side-image.width)//2,pad+(side-image.height)//2))
        def payload(img):
            codes=zxingcpp.read_barcodes(img)
            if len(codes)!=1 or codes[0].format!=zxingcpp.BarcodeFormat.QRCode:
                raise ValueError()
            value=codes[0].text
            if not valid_public_url(value):
                raise ValueError()
            return value
        url=payload(canvas)
        image=canvas.resize((SIZE,SIZE),Image.Resampling.NEAREST)
        for sample in (image,image.resize((256,256),Image.Resampling.NEAREST),
                       image.resize((245,245),Image.Resampling.BILINEAR)):
            if payload(sample)!=url:
                raise ValueError()
        out=io.BytesIO()
        image.save(out,format='PNG',optimize=True)
        png=out.getvalue()
        if len(png)>MAX_PNG:
            raise ValueError()
        return url,png
    except (ValueError,TypeError,OSError,RuntimeError,Image.DecompressionBombError,ApiError):
        raise ApiError(400,'Загрузи читаемый одиночный QR с публичной HTTPS-ссылкой (PNG, JPG или WebP, до 1,5 МБ, квадратное изображение)') from None
