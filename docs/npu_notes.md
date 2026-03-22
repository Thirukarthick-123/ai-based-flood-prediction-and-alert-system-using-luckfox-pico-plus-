# NPU Driver Investigation Notes

## Hardware
- Board: Luckfox Pico Plus (RV1103, armv7l, uClibc)
- NPU Driver: v0.9.2 (loaded as rknpu.ko)
- librknnmrt: v1.6.0 (Jan 2024)
- Kernel: 5.10.160 (built May 2025)

## Problem
`rknn_inputs_set` and `rknn_outputs_get` both return `-5` 
(RKNN_ERR_CTX_INVALID) on this board.

## Root Cause
NPU driver v0.9.2 has a bug where the standard high-level API 
(rknn_inputs_set / rknn_outputs_get) does not work.

## Solution: Zero-Copy API
Use the low-level zero-copy API instead:
1. `rknn_init()` with file path (not buffer)
2. `rknn_query(RKNN_QUERY_NATIVE_INPUT_ATTR)`  - cmd=8
3. `rknn_query(RKNN_QUERY_NATIVE_NHWC_OUTPUT_ATTR)` - cmd=11
4. `rknn_create_mem()` for input and output
5. `rknn_set_io_mem()` to bind memory
6. Write quantized INT8 to `in_mem->virt_addr`
7. `rknn_mem_sync(RKNN_MEMORY_SYNC_TO_DEVICE)`
8. `rknn_run()`
9. `rknn_mem_sync(RKNN_MEMORY_SYNC_FROM_DEVICE)`
10. Read INT8 from `out_mem->virt_addr`, dequantize

## Key Findings
- rknn_inputs_set: BROKEN (returns -5)
- rknn_outputs_get: BROKEN (returns -5)
- rknn_set_io_mem: WORKS (returns 0)
- rknn_run: WORKS (returns 0)
- NPU writes output to virt_addr after rknn_mem_sync FROM_DEVICE

## Model Requirements
- Toolkit: RKNN toolkit 1.6.0 (Linux x86_64)
- Target: rv1103
- Quantization: INT8 asymmetric required (do_quantization=True)
- ONNX opset: 11 (use dynamo=False in torch.onnx.export)
- Input: [1, 4] float32 -> quantized to INT8 at runtime
- Output: [1, 1] INT8 -> dequantize: (val - zp) * scale

## librknnmrt Version Compatibility
| Runtime | Driver Required | Works on board? |
|---------|----------------|-----------------|
| 1.6.0   | 0.9.2          | YES (with zero-copy only) |
| 2.3.2   | needs glibc    | NO (board has uClibc) |

## C Binary
`rknn_infer.c` implements the zero-copy API.
Python calls it via subprocess since ctypes has alignment issues.

## Updates (Integration Phase)
- **Deployment Strategy**: The C binary implementation has been proven highly robust and handles predictions without causing Python memory leaks. It has been fully integrated into the main `inference.py` pipeline.
- **Fail-Safe Fallback**: Although the zero-copy C binary works, `inference.py` was updated to retain a local Python `rknnlite` fallback procedure just in case the binary ever fails to execute or locate the model file, ensuring continuous 24/7 logging.
