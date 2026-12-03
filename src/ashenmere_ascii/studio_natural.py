"""Measured atlas tone response and linear-light opaque compositing."""
from functools import lru_cache

import numpy as np
from PIL import Image

Y = np.array([.2126, .7152, .0722], np.float32)
FRACTIONS = np.arange(256, dtype=np.float32) / 255
GAIN_LIMIT = 4.
RADIUS = 4
TILE_CACHE_BYTES = 32 * 2**20


def decode(x):
    return np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)


DECODE = decode(FRACTIONS)
levels = np.linspace(0, 1, 65536, dtype=np.float32)
ENCODE = np.rint(np.where(levels <= .0031308, levels * 12.92,
                           1.055 * levels ** (1/2.4) - .055) * 255).astype(np.uint8)


def encode(rgb):
    return ENCODE[np.rint(np.clip(rgb, 0, 1) * 65535).astype(np.uint16)]


@lru_cache(maxsize=6)
def blend_table(background):
    bg = DECODE[background]
    table = encode(bg + FRACTIONS[None,:] * (DECODE[:,None] - bg))
    table.setflags(write=False)
    return table


def rank(density, count):
    return np.floor(density*(count-1)+1e-5).astype(np.int32)


def atlas_response(ramp, masks):
    _, ch, cw = masks.shape
    cover = masks.mean(axis=(1,2)).astype(np.float32)/255
    available = (np.asarray(list(ramp)) != ' ') & (cover > 0)
    neighbors = []
    for base in range(len(ramp)):
        options = [i for i in range(max(0,base-RADIUS),min(len(ramp),base+RADIUS+1)) if available[i]]
        neighbors.append(sorted(options, key=lambda i:(abs(i-base),i)) or [base])
    # The blend table is indexed by foreground then alpha. Histogram avoids
    # materializing 256 copies of a large atlas just to measure its response.
    histogram = np.stack([np.bincount(mask.ravel(), minlength=256) for mask in masks]).astype(np.float32)
    response = (histogram @ DECODE[blend_table(0)].T) / (cw*ch)
    return cover, neighbors, response


class TonePlan:
    def __init__(self, ramp, masks, gamma, luminance):
        cover, neighbors, response = atlas_response(ramp, masks)
        self.cover = cover
        refs = np.flatnonzero((np.array(list(ramp)) != ' ') & (cover > 0))
        self.scale = float(cover[refs[-1]]) if refs.size else 0.
        possible = np.unique(cover)
        self.levels = possible
        self.search = np.zeros((len(ramp), possible.size+1), np.int32)
        for current, choices in enumerate(neighbors):
            fallback = max(choices, key=lambda i:cover[i])
            for j, value in enumerate(possible):
                self.search[current,j] = next((i for i in choices if cover[i] >= value), fallback)
            self.search[current,-1] = fallback

        selected = rank(FRACTIONS**gamma, len(ramp))
        mask = (FRACTIONS*255 >= luminance) & (np.array(list(ramp))[selected] != ' ')
        shoulder = np.clip((DECODE-.30)/.70, 0, 1)
        boost = min(.14*self.scale, max(0., .98*float(cover.max())-self.scale))
        goal = DECODE * (self.scale + boost * shoulder*shoulder*(3-2*shoulder))
        ink_cap = encode(np.minimum(DECODE*GAIN_LIMIT,1))
        self.neutral_ids = selected.copy()
        self.neutral_ink = np.zeros(256, np.uint8)
        self.coefficient = np.full(256, self.scale, np.float32)
        upper = 1.
        for code in range(255,-1,-1):
            if not mask[code]:
                # Keep user-authored blanks and the luminance threshold.
                upper = 1.
                continue
            base = selected[code]
            choices = neighbors[base]
            requested = min(upper, float(goal[code]))
            best = -1.
            index = 0
            chosen = base
            for option in choices:
                at = min(int(np.searchsorted(response[option], requested, side='right')-1), int(ink_cap[code]))
                value = float(response[option,at])
                if value > best+.00020:
                    chosen, index, best = option, at, value
                if requested - best <= .001:
                    break
            self.neutral_ids[code],self.neutral_ink[code] = chosen,index
            upper = best
            self.coefficient[code] = best/max(float(DECODE[code]),1e-8)



    def cells(self, adjusted, luma, density, ids, active, background, palette=None):
        tone = np.rint(np.clip(luma, 0, 1)*255).astype(np.uint8)
        scale = self.coefficient[tone]
        if palette is None:
            rgb = decode(adjusted)
        else:
            rgb = DECODE[palette]
            scale *= density
        bg = DECODE[background]
        delta = rgb - bg
        black = not np.any(background)
        if black:
            bound = 1 / np.maximum(delta.max(axis=2), 1/GAIN_LIMIT)
        else:
            epsilon = np.float32(1e-8)
            toward_white = (1-bg)/np.maximum(delta,epsilon)
            toward_black = bg/np.maximum(-delta,epsilon)
            bounds = np.where(delta > epsilon,toward_white,np.where(delta < -epsilon,toward_black,GAIN_LIMIT))
            bound = np.minimum(bounds.min(axis=2),GAIN_LIMIT)
        threshold = scale/np.maximum(bound,1e-8)
        search = self.search[ids,np.searchsorted(self.levels,threshold)]
        shortfall = (scale - bound*self.cover[ids]) * (np.abs(delta) @ Y)
        ids = np.where(active & (threshold > self.cover[ids]) & (shortfall > .005), search, ids)
        required = scale/np.maximum(self.cover[ids],1e-6)
        ink = encode(bg + delta*np.minimum(bound,required)[...,None])
        if black and palette is None:
            neutral = active & (adjusted[...,0] == adjusted[...,1]) & (adjusted[...,0] == adjusted[...,2])
            # Use measured 8-bit responses without quantizing sub-code tone adjustments.
            neutral &= np.abs(rgb[...,0]-DECODE[tone]) <= (1/65535)
            ids = np.where(neutral,self.neutral_ids[tone],ids)
            ink[neutral] = self.neutral_ink[tone[neutral],None]
        return ids, ink, active

class LinearRaster:
    def __init__(self, masks, background):
        self.background = background
        self.tables = tuple(blend_table(int(c)) for c in background)
        distinct = dict(zip(map(int,background),self.tables))
        self.tiles = {}
        if masks.size * 256 * len(distinct) <= TILE_CACHE_BYTES:
            self.tiles = {bg: np.ascontiguousarray(table[:,masks].transpose(1,0,2,3))
                          for bg,table in distinct.items()}

    def compose(self, masks, ids, ink, active, size):
        rows,cols = ids.shape
        ch,cw = masks.shape[1:]
        output = np.empty((rows,ch,cols,cw,3), np.uint8)
        if self.tiles:
            for channel,bg in enumerate(self.background):
                values = np.where(active,ink[...,channel],bg)
                output[...,channel] = self.tiles[int(bg)][ids,values].transpose(0,2,1,3)
        else:
            alpha = masks[ids] * active[...,None,None]
            for channel,table in enumerate(self.tables):
                output[...,channel] = table[ink[...,channel,None,None],alpha].transpose(0,2,1,3)
        tile = Image.fromarray(output.reshape(rows*ch,cols*cw,3))
        return tile.resize(size,Image.Resampling.LANCZOS) if tile.size != size else tile
