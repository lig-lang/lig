# LIG 用の DLL の作り方

[`calldll`](spec.md) で呼べる DLL の決まり。使い方は言語仕様を参照。

関数はすべて次の形にする。

```c
const char *関数名(const char *text);
```

```cpp
// C++ で書く例
extern "C" __declspec(dllexport) const char *confirm(const char *text) {
    // text を表示し、答えを待つ
    return "yes";
}
```

- 文字列は UTF-8 で、終わりに 0 を置く。LIG は改行を変換しない。
- `text` を使えるのは、関数が終わるまで。後でも使うなら、写しを作る。
- 返す文字列は DLL が持つ。LIG は受け取るとすぐ写しを作るので、次に呼ばれるまで残しておけばよい。
- 返すものがなければ `""` を返す。`NULL` は Error になる。
- 複数の値は、ライブラリと DLL の間で決めた形の文字列にする。
- 64 ビット（x64）で作る。Windows では `.dll`、Linux では `.so`。LIG は書かれたパスのまま開くので、Linux では `calldll("window.so", …)` と書く。

関数の形が違っても、LIG は見分けられない。引数の数や型が違う既存の DLL を呼ぶときは、間にこの形の DLL を挟む。

Windows では、DLL が必要とする別の DLL を、その DLL と同じフォルダと Windows のフォルダから探す。

## 長い仕事と、LIG への知らせ

呼ばれている間、LIG は次へ進まない。長くかかる仕事は DLL が裏で進める。DLL から LIG の関数は呼べないので、「次の出来事が起きるまで待って返す」関数を DLL に作り、LIG のほうから受け取りに行く。

```lig
loop alive
    event = calldll("window.dll", "nextevent", "")
```

動く例は [audit/dll-sample.c](../../audit/dll-sample.c) にある。
