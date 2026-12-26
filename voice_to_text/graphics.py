"""查詢顯示卡：名稱、記憶體、是否支援 Direct3D 11.0。"""
import ctypes as C
import uuid
from dataclasses import dataclass

from .com import HRESULT, PTR, method, release

_IID_FACTORY1 = uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
_SOFTWARE_ADAPTER = 2
_FEATURE_LEVEL_11_0 = 0xB000
_FEATURE_OPTIONS2 = 14


class _AdapterDesc(C.Structure):
	_fields_ = [
		("name", C.c_wchar * 128),
		("vendor", C.c_uint32),
		("device", C.c_uint32),
		("subsystem", C.c_uint32),
		("revision", C.c_uint32),
		("dedicated_video", C.c_size_t),
		("dedicated_system", C.c_size_t),
		("shared_system", C.c_size_t),
		("luid", C.c_int64),
		("flags", C.c_uint32),
	]


@dataclass(frozen=True)
class Gpu:
	name: str
	memory: int  # 專用記憶體，bytes
	supported: bool  # 支援 Direct3D 11.0
	integrated: bool


def _probe(adapter):
	"""回傳 (支援 11.0, 是否與系統共用記憶體)。"""
	device, context = PTR(), PTR()
	levels = (C.c_uint32 * 1)(_FEATURE_LEVEL_11_0)
	create = C.WinDLL("d3d11").D3D11CreateDevice
	create.restype = HRESULT
	hr = create(adapter, 0, None, 0, levels, 1, 7, C.byref(device), None, C.byref(context))
	try:
		if hr < 0:
			return False, False
		options = (C.c_uint32 * 8)()
		check = method(device, 33, HRESULT, C.c_uint32, PTR, C.c_uint32)
		if check(_FEATURE_OPTIONS2, options, C.sizeof(options)) < 0:
			return True, False
		return True, bool(options[7])
	finally:
		release(context)
		release(device)


def list_gpus():
	"""列出實體顯示卡，不含軟體模擬。"""
	factory = PTR()
	create = C.WinDLL("dxgi").CreateDXGIFactory1
	create.restype = HRESULT
	hr = create(C.create_string_buffer(_IID_FACTORY1, 16), C.byref(factory))
	if hr < 0:
		raise OSError(f"無法查詢顯示卡（0x{hr & 0xFFFFFFFF:08X}）")
	gpus = []
	try:
		index = 0
		while True:
			adapter = PTR()
			if method(factory, 12, HRESULT, C.c_uint32, C.POINTER(PTR))(index, C.byref(adapter)) < 0:
				return gpus
			index += 1
			try:
				desc = _AdapterDesc()
				method(adapter, 10, HRESULT, C.POINTER(_AdapterDesc))(C.byref(desc))
				if not desc.flags & _SOFTWARE_ADAPTER:
					gpus.append(Gpu(desc.name, desc.dedicated_video, *_probe(adapter)))
			finally:
				release(adapter)
	finally:
		release(factory)


def best_gpu(gpus):
	"""優先選獨立顯示卡，再選記憶體較大的。"""
	usable = [gpu for gpu in gpus if gpu.supported]
	return max(usable, key=lambda gpu: (not gpu.integrated, gpu.memory), default=None)
