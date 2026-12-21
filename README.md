# Krea студия

Удобное окно для локальной **Krea 2** (и её дообучений, например VisualNOVA) поверх ComfyUI на Windows с видеокартой NVIDIA.

- модель и до 5 лор с весами, свои пресеты;
- реф на позу: глубина / скелет / обе, с ползунком силы;
- форматы 3:4, 4:3, 16:9, 9:16, 1:1, 2:3, 3:2 или «как у рефа», 1K / 2K, 1–8 вариантов, сид;
- «Сравнить лору»: до 4 лор сразу (каждая своим рядом) на нескольких весах с одним сидом + лист сравнения с подписями;
- кнопка «⬆ Обновить до X» заметная и показывает, что нового (история в `version.json` → `changes`);
- очередь с отменой, история картинок, просмотр, копирование в буфер, «взять рефом», «ещё таких же»;
- «✦ Промпт по картинке»: описание картинки текстовым кодировщиком самой Krea 2 (Qwen3-VL 4B), без лишних моделей;
- «✕ Стереть» промпт (Ctrl+Z вернёт) и «📚 Библиотека» промптов (`krea-studio\prompts.json`: сохранить, найти, вставить, переименовать, обновить);
- «🧹 Очистить», 🗑 у пачки, у картинки и в просмотре (Delete): картинки студии уходят в Корзину Windows, другие картинки ComfyUI не трогаются;
- замер видеокарты: память, загрузка, температура;
- **«⚡ Сделать быструю копию»**: модель в bf16 (VisualNOVA, 26 ГБ) переводится в fp8 со шкалами (13 ГБ, формат как у
  `krea2_*_fp8_scaled` от Comfy-Org, `fp8.py`). Копия целиком влезает в 24 ГБ видеокарты, а на RTX 40xx часть слоёв
  считается прямо в fp8. Исходник не трогается, у пресетов появляются близнецы «⚡ fp8»;
- лёгкие превью истории (`/krea/api/thumb`, JPEG 640 px в `output\krea_studio\.thumbs`);
- оценка времени по реальным замерам этого компьютера;
- кнопка **«⬆ Обновить»** появляется сама, когда здесь выходит новая версия.

## Как устроено

Это «узел» ComfyUI без узлов: папка репозитория кладётся в `ComfyUI\custom_nodes\krea_studio\`,
окно открывается по адресу `http://127.0.0.1:8188/krea/`.

`launcher\` — запуск с рабочего стола (кладётся в `<папка установки>\krea-studio\`, а `krea-engine.ps1` — в саму папку установки):
- `krea-studio.pyw` — главный запуск: ярлык ведёт на `ComfyUI_windows_portable\python_embeded\pythonw.exe "<папка>\krea-studio\krea-studio.pyw"`; скрыто включает движок и открывает окно Edge с заставкой «Включаю Krea…» (без VBScript, который в свежих Windows выключен);
- `Krea студия.vbs` — старый запуск, оставлен для совместимости;
- `krea-engine.ps1` — включает / выключает ComfyUI (`-Quiet`, `-Stop -Quiet`);
- `start.html`, `krea.ico`.

Пресеты и настройки окна лежат в `<папка установки>\krea-studio\` и обновлением не трогаются.
Картинки — в `ComfyUI\output\krea_studio\ДАТА\`, настройки каждой картинки зашиты в сам PNG.

## Что нужно ComfyUI

Узлы: [comfyui-krea2-controlnet](https://github.com/facok/comfyui-krea2-controlnet),
[comfyui-krea2-ostris-edit](https://github.com/ostris/comfyui-krea2-ostris-edit),
[comfyui_controlnet_aux](https://github.com/Fannovel16/comfyui_controlnet_aux).
Модели: `text_encoders\qwen3vl_4b_fp8_scaled.safetensors`, `vae\qwen_image_vae.safetensors`
([Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2)), модель Krea 2 Turbo в `diffusion_models`,
`loras\krea2_depth_control_lora.safetensors`, `loras\krea2_turbo_openpose_controlnet.safetensors`.

Коллегам всё это ставит одним окном «Установщик Krea-студии» (у Алисы, не в этом репо).

Версия — в `version.json`.
