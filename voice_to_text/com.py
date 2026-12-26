"""用 ctypes 呼叫 COM 物件的小工具。"""
import ctypes as C

HRESULT = C.c_int32
PTR = C.c_void_p
S_OK = 0
S_FALSE = 1


def method(obj, slot, restype, *argtypes):
	"""取得 COM 物件虛擬函式表第 slot 個方法（0～2 是 IUnknown）。"""
	vtable = C.cast(obj, C.POINTER(C.POINTER(PTR))).contents
	func = C.WINFUNCTYPE(restype, PTR, *argtypes)(vtable[slot])
	return lambda *args: func(obj, *args)


def release(obj):
	"""釋放 COM 物件；可重複呼叫。"""
	if obj:
		method(obj, 2, C.c_uint32)()
		obj.value = None
