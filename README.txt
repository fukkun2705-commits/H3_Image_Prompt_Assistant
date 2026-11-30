H3 Image Prompt Assistant v2.34

Windows向けのMiniMax H3-Image用英語プロンプト作成ツールです。
Python 3と、AI生成を使用する場合は起動済みのOllamaが必要です。
ZIPを展開し、「起動.bat」を実行してください。

T2I・画像編集ともに「英文生成後にOllamaモデルを解放」を切り替えられます。
初期値はONです。OFFではOllamaの通常の保持設定に従います。
切り替えは次の英文生成から適用されます。

■ Text to Image
起動時にText to Imageが開きます。被写体・内容を入力してください。
画風の種類と描写の指定はImage Editと共通です。
任意で画風、縦横比、構図、背景、照明、文字などを指定できます。
Ollamaモデルを選び、生成した英文をComfyUIのT2IワークフローのPE OFFに貼り付けます。
出力アスペクト比を使う場合は、ComfyUI側で解像度を設定します。
推論モードはOFFで動作します。

「参照画像の役割」は任意です。参照画像1、参照画像2のように日本語で入力できます。
実際の画像はComfyUIの MiniMaxH3ImageConditioning の image_1、image_2 に番号順に接続します。
生成された英文の <Picture 1>、<Picture 2> が接続順と合っていることを確認してください。

■ Image Edit
編集指示、必要に応じて参照画像の役割、構図、画風などを指定します。
Ollamaモードでは、標準編集WFを参考にした短いテキスト専用ルールで、明示された編集指示を英語に整え、変更する箇所の見た目を具体化します。編集内容に合わせ、形状・質感・配置・光など必要な描写を補足します。画風を選ぶと、編集内容・参照画像の役割・画風を完成画像の英文にまとめます。構図プリセットは英文生成後に追加します。
生成時間にはOllamaの初回モデル読み込みと応答待ちも含まれます。
ツールに渡すのはテキストです。参照画像はComfyUI側に読み込んでください。
編集指示の英文化にはOllamaを使います。構図だけを指定する場合は、編集指示を空欄にするとOllamaなしで生成できます。
英文はComfyUIの編集WFでPE OFFにして使用します。アスペクト比はComfyUI側で設定してください。

■ ルール文の出典
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_minimax_h3_image_t2i.json
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_minimax_h3_image_edit.json
編集用は標準WFの参照画像の扱いと不要な変更を避ける方針を、テキスト入力向けに短くまとめています。
