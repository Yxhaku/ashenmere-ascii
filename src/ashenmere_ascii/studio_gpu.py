"""Optional WebGPU compositor for the Natural Calibrated export renderer."""
import asyncio
from time import perf_counter_ns

import numpy as np
from PIL import Image

from .studio_animation import check_cancel
from .studio_raster import compose
from .studio_natural import blend_table

SHADER = r"""
@group(0) @binding(0) var<uniform> params: vec4<u32>;
@group(0) @binding(1) var<storage,read> atlas: array<u32>;
@group(0) @binding(2) var<storage,read> cells: array<u32>;
@group(0) @binding(3) var<storage,read_write> output: array<u32>;
@group(0) @binding(4) var<storage,read> response: array<u32>;

fn blend(c:u32,b:u32,a:u32)->u32 {
    return (c*a+b*(255u-a)+127u)/255u;
}

@compute @workgroup_size(8,8,1)
fn main(@builtin(global_invocation_id) p:vec3<u32>) {
    let w=params.x; let cw=params.y; let ch=params.z; let b=params.w;
    if (p.x>=w || p.y>=arrayLength(&output)/w) { return; }
    let cell=cells[(p.y/ch)*(w/cw)+(p.x/cw)];
    let index=((cell>>24u)&127u)*cw*ch+(p.y%ch)*cw+(p.x%cw);
    let a=select(0u,atlas[index],(cell & 0x80000000u)!=0u);
    var pixel=(cell & 0xffffffu) | (a<<24u);
    if (b>>24u==0u) {
        let r=blend(cell&255u,b&255u,a);
        let g=blend((cell>>8u)&255u,(b>>8u)&255u,a);
        let bl=blend((cell>>16u)&255u,(b>>16u)&255u,a);
        pixel=r | (g<<8u) | (bl<<16u);
    }
    if (b>>24u==2u) {
        let r=response[(cell&255u)*256u+a];
        let g=response[65536u+((cell>>8u)&255u)*256u+a];
        let bl=response[131072u+((cell>>16u)&255u)*256u+a];
        pixel=r | (g<<8u) | (bl<<16u);
    }
    output[p.y*w+p.x]=pixel;
}
"""


def pack_rgb(rgb):
    a = np.asarray(rgb, dtype=np.uint32)
    return a[..., 0] | (a[..., 1] << 8) | (a[..., 2] << 16)


def pack_cells(ids, colors, active):
    return pack_rgb(colors) | (ids.astype(np.uint32) << 24) | (active.astype(np.uint32) << 31)


class Compositor:
    def __init__(self, cancel=lambda: False):
        import wgpu

        self.wgpu = wgpu
        self.cancel = cancel
        self.device = None
        self.loop = asyncio.new_event_loop()
        try:
            self.device = self.loop.run_until_complete(self._open_device())
            self.queue = self.device.queue
            self.pipeline = self.device.create_compute_pipeline(
                layout='auto', compute={'module': self.device.create_shader_module(code=SHADER),
                                        'entry_point': 'main'})
        except BaseException:
            self.close()
            raise
        self.buffers = ()
        self.masks = None
        self.geometry = None
        self.linear = False
        self.stages = ()
        self.peak_buffer_bytes = 0

    async def _open_device(self):
        check_cancel(self.cancel)
        adapter = await asyncio.wait_for(
            self.wgpu.gpu.request_adapter_async(power_preference='high-performance'), timeout=3)
        if adapter is None or adapter.info['adapter_type'] == 'CPU':
            raise RuntimeError('No hardware WebGPU adapter')
        check_cancel(self.cancel)
        return await asyncio.wait_for(
            adapter.request_device_async(label='Ashenmere ASCII renderer'), timeout=3)

    async def _map(self):
        await asyncio.wait_for(self.readback.map_async(self.wgpu.MapMode.READ), timeout=3)

    def _prepare(self, masks, shape, background, transparent):
        usage = self.wgpu.BufferUsage
        ch, cw = masks.shape[1:]
        rows, cols = shape
        self.width, self.height = w, h = cols * cw, rows * ch
        geometry = masks.shape, shape
        if self.geometry != geometry:
            byte_count = w * h * 4
            for buffer in self.buffers:
                buffer.destroy()
            make = self.device.create_buffer
            self.params = make(size=16, usage=usage.UNIFORM | usage.COPY_DST)
            self.atlas = make(size=masks.size * 4, usage=usage.STORAGE | usage.COPY_DST)
            self.cells = make(size=rows * cols * 4, usage=usage.STORAGE | usage.COPY_DST)
            self.output = make(size=byte_count, usage=usage.STORAGE | usage.COPY_SRC)
            self.readback = make(size=byte_count, usage=usage.MAP_READ | usage.COPY_DST)
            self.response = make(size=3*65536*4, usage=usage.STORAGE | usage.COPY_DST)
            self.buffers = self.params, self.atlas, self.cells, self.output, self.readback, self.response
            self.peak_buffer_bytes = max(self.peak_buffer_bytes, sum(b.size for b in self.buffers))
            self.group = self.device.create_bind_group(
                layout=self.pipeline.get_bind_group_layout(0),
                entries=[{'binding': i, 'resource': {'buffer': buffer}}
                         for i, buffer in enumerate((*self.buffers[:4], self.response))])
            self.geometry = geometry
            self.masks = None
            self.params_key = None
        if masks is not self.masks:
            self.queue.write_buffer(self.atlas, 0, np.ascontiguousarray(masks, dtype=np.uint32))
            self.masks = masks
        mode = 1 if transparent else 2 if self.linear else 0
        key = (*background, mode)
        if self.params_key != key:
            params = np.array([w, cw, ch, int(pack_rgb(background)) | (mode << 24)],
                              dtype=np.uint32)
            self.queue.write_buffer(self.params, 0, params)
            if mode == 2:
                tables = np.asarray([blend_table(int(c)) for c in background], dtype=np.uint32)
                self.queue.write_buffer(self.response, 0, tables)
            self.params_key = key

    def __call__(self, masks, ids, colors, active, background, transparent, size):
        check_cancel(self.cancel)
        start = perf_counter_ns()
        self._prepare(masks, ids.shape, background, transparent)
        w, h = self.width, self.height
        self.queue.write_buffer(self.cells, 0, pack_cells(ids, colors, active))
        uploaded = perf_counter_ns()
        encoder = self.device.create_command_encoder()
        commands = encoder.begin_compute_pass()
        commands.set_pipeline(self.pipeline)
        commands.set_bind_group(0, self.group)
        commands.dispatch_workgroups((w + 7) // 8, (h + 7) // 8)
        commands.end()
        encoder.copy_buffer_to_buffer(self.output, 0, self.readback, 0, self.output.size)
        self.queue.submit([encoder.finish()])
        self.loop.run_until_complete(self._map())
        mapped = perf_counter_ns()
        try:
            mode = 'RGBA' if transparent else 'RGB'
            raw = self.readback.read_mapped(copy=False)
            # frombytes owns the pixels before the mapping is released.
            im = Image.frombytes(mode, (w, h), raw, 'raw', 'RGBA' if transparent else 'RGBX')
        finally:
            self.readback.unmap()
        check_cancel(self.cancel)
        copied = perf_counter_ns()
        if im.size != size:
            im = im.resize(size, Image.Resampling.LANCZOS)
        self.stages = tuple((b - a) / 1e6 for a, b in zip(
            (start, uploaded, mapped, copied), (uploaded, mapped, copied, perf_counter_ns())))
        return im

    def close(self):
        device, self.device = self.device, None
        try:
            if device is not None:
                device.destroy()
        finally:
            self.loop.close()


def should_accelerate(settings, timing):
    # Full MP4 measurements qualified colored opaque canvases at 1080p and above.
    return (settings.width * settings.height >= 1920 * 1080 and timing.length >= 48
            and not settings.transparent and settings.background != '#000000')


class ExportCompositor:
    def __init__(self, cancel, status, *, cpu=None, frames=None):
        self.cancel = cancel
        self.status = status
        self.gpu = None
        self.disabled = False
        self.qualified = False
        self.cpu = cpu
        self.frames = frames
        self.startup_ns = 0
        self.frames_seen = 0

    def _disable(self):
        self.disabled = True
        self.close()
        if self.qualified:
            self.status('ASCII rendering: CPU fallback')

    def __call__(self, *args):
        check_cancel(self.cancel)
        cpu = self.cpu or compose
        self.frames_seen += 1
        if self.disabled:
            return cpu(*args)
        reference = None
        try:
            import wgpu
        except ImportError:
            self._disable()
            return cpu(*args)
        try:
            if self.gpu is None:
                start = perf_counter_ns() if self.frames is not None else 0
                self.gpu = Compositor(self.cancel)
                self.gpu.linear = self.cpu is not None
                self.gpu(*args)  # Pay the first dispatch cost before timing.
                if self.frames is not None:
                    self.startup_ns = perf_counter_ns() - start
                return cpu(*args)
            if self.qualified:
                return self.gpu(*args)
            start = perf_counter_ns()
            reference = cpu(*args)
            cpu_ns = perf_counter_ns() - start
            start = perf_counter_ns()
            candidate = self.gpu(*args)
            gpu_ns = perf_counter_ns() - start
            saving = cpu_ns - gpu_ns
            # Require enough savings to repay initialization, with margin
            # for the encoder and any repeated input frames.
            startup_repaid = (self.frames is None or
                              saving * (self.frames - self.frames_seen) > 2*self.startup_ns)
            if gpu_ns > .8 * cpu_ns or saving < 12_000_000 or not startup_repaid or candidate != reference:
                self._disable()
                return reference
            self.qualified = True
            self.status('ASCII rendering: WebGPU')
            return candidate
        except InterruptedError:
            raise
        except (ImportError, OSError, RuntimeError, MemoryError, wgpu.GPUError, wgpu.GPUPipelineError):
            self._disable()
            check_cancel(self.cancel)
            return reference if reference is not None else cpu(*args)

    def close(self):
        if self.gpu is not None:
            gpu, self.gpu = self.gpu, None
            try:
                gpu.close()
            except (OSError, RuntimeError, gpu.wgpu.GPUError):
                pass  # A lost device may also reject destroy.
