"""شبکهٔ لب‌خوانیِ LatentSync (ByteDance، مجوزِ Apache-2.0، https://github.com/bytedance/LatentSync).

فقط تعریفِ شبکه آورده شده (unet، unet_blocks، attention، motion_module، resnet، utils) + نقابِ دهان (mask.png) و فیلترِ mel ویسپر.
تغییرِ ما: `zero_rank_log` درون‌خطی شد تا کتابخانه‌های آموزش لازم نباشد. بقیهٔ خط (صورت، صدا، چسباندن) در `processing/lipsync_engine.py` است."""
