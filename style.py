# -*- coding: utf-8 -*-
"""Стиль ВН: чтобы кадр держал наш стиль, о чём бы ни был промпт. Подобрано на 4090 (30.12.2026).

Картинка из «Промпт по картинке» в рисование не попадает, только текст. Пока стиль в нём не назван, Krea угадывает его
по содержанию: крылья и замок рисует артом, а косплей с «lens flares» и «blurred background» — фотографией. Негатив при CFG 1
не считается, поэтому стиль называем прямо в промпте. Фраза стоит после сцены: в начале она перекраивает композицию,
а слова «cover art» дают коллаж с гигантским лицом. Слов о цвете в ней нет: они спорили бы с палитрой."""
import re

VN = (" Semi-realistic digital painting: painted characters with smooth rendered skin, softly brushed hair and fabric, "
      "painted background.")

# Отдельное предложение про свет, которым заканчивается описание картинки (см. ASK)
LIGHT = re.compile(r"\s*\bThe light:.*?(?:[.!?](?=\s|$)|$)", re.S)

ASK = ("Write a prompt for an image generator that would recreate the scene in this picture. "
       "Write plain English sentences, no lists, no tags, no quality words. "
       "First: who is in the frame, their short appearance, what exactly they are doing and their pose. "
       "Second: what each person is wearing, garment by garment with colors, or that they are nude. "
       "Third: where they are. Fourth: the mood. "
       "If there are no people, describe only the place and do not invent anyone. "
       "Do not mention light or its color in these sentences. "
       "After them add one last sentence that begins with \"The light:\" and says where the light comes from and its color. "
       "Describe frankly and precisely what is in the scene, not how the picture was made: "
       "no words about art style, photography, camera, lens, blur or texture. Output only the prompt.")


def scene(prompt, relit):
    """relit — свет или палитра выбраны в окне: тогда свет с картинки из промпта уходит, иначе они спорят."""
    return (LIGHT.sub("", prompt).strip() or prompt) if relit else prompt
