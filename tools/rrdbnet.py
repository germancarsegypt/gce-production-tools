# -*- coding: utf-8 -*-
"""rrdbnet — Real-ESRGAN (RRDBNet x4) على torch، من غير basicsr.

الأوزان: tools/models/RealESRGAN_x4plus.pth (params_ema).
توليدي: بيضيف تفاصيل مش في الأصل. ممنوع على صور فيها نص أو أرقام.
"""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


class ResidualDenseBlock(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.conv1 = nn.Conv2d(nf, gc, 3, 1, 1)
        self.conv2 = nn.Conv2d(nf + gc, gc, 3, 1, 1)
        self.conv3 = nn.Conv2d(nf + 2 * gc, gc, 3, 1, 1)
        self.conv4 = nn.Conv2d(nf + 3 * gc, gc, 3, 1, 1)
        self.conv5 = nn.Conv2d(nf + 4 * gc, nf, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x):
        x1 = self.lrelu(self.conv1(x))
        x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
        return x5 * 0.2 + x


class RRDB(nn.Module):
    def __init__(self, nf, gc=32):
        super().__init__()
        self.rdb1 = ResidualDenseBlock(nf, gc)
        self.rdb2 = ResidualDenseBlock(nf, gc)
        self.rdb3 = ResidualDenseBlock(nf, gc)

    def forward(self, x):
        out = self.rdb1(x)
        out = self.rdb2(out)
        out = self.rdb3(out)
        return out * 0.2 + x


class RRDBNet(nn.Module):
    def __init__(self, nf=64, nb=23, gc=32):
        super().__init__()
        self.conv_first = nn.Conv2d(3, nf, 3, 1, 1)
        self.body = nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
        self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = nn.Conv2d(nf, 3, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x):
        feat = self.conv_first(x)
        feat = feat + self.conv_body(self.body(feat))
        feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
        feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
        return self.conv_last(self.lrelu(self.conv_hr(feat)))


_CACHE = {}


def load(weights_path):
    if weights_path in _CACHE:
        return _CACHE[weights_path]
    sd = torch.load(weights_path, map_location="cpu", weights_only=True)
    sd = sd.get("params_ema", sd)
    net = RRDBNet()
    missing, unexpected = net.load_state_dict(sd, strict=False)
    if missing:
        raise RuntimeError("أوزان ناقصة: %s" % list(missing)[:5])
    net.eval()
    _CACHE[weights_path] = (net, len(unexpected))
    return _CACHE[weights_path]


def _run(net, arr, tile=256, pad=8):
    h, w = arr.shape[:2]
    out = np.zeros((h * 4, w * 4, 3), dtype=np.float32)
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            y0, y1 = max(0, y - pad), min(h, y + tile + pad)
            x0, x1 = max(0, x - pad), min(w, x + tile + pad)
            crop = arr[y0:y1, x0:x1]
            t = torch.from_numpy(crop.transpose(2, 0, 1)[None]).float() / 255.0
            with torch.no_grad():
                o = net(t).clamp(0, 1)[0].numpy().transpose(1, 2, 0)
            oy0, ox0 = (y - y0) * 4, (x - x0) * 4
            oh, ow = min(tile, h - y) * 4, min(tile, w - x) * 4
            out[y * 4:y * 4 + oh, x * 4:x * 4 + ow] = o[oy0:oy0 + oh, ox0:ox0 + ow]
    return out


def upscale(img_bgr, width, weights_path, tile=256):
    import cv2
    net, _ = load(weights_path)
    arr = img_bgr[:, :, ::-1].astype(np.float32) / 255.0  # BGR→RGB
    up = _run(net, arr, tile=tile)
    up = (np.clip(up, 0, 1) * 255).round().astype(np.uint8)[:, :, ::-1]
    h = int(round(up.shape[0] * width / up.shape[1]))
    return cv2.resize(up, (width, h), interpolation=cv2.INTER_AREA)
