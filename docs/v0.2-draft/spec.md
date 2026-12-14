# LIG 0.2 言語仕様案

各コードブロックは独立した例です。結果は行末のコメントに書きます。別ファイルが必要な例では、ファイル名をコメントで示します。

## 1. 0.1との違い

sym は設けない。
outerも設けない.

隠れた優先順位や事前スキャンで式の読み方を決めない。

## 2. 値とベクトル

```lig
//ラベル付けにあたる変数
number = 42                       // num。整数と実数を扱う。
text = "hello"                    // str
ready = true                      // bool。値は true と false。

//ポインタ変数
output = print                    // func。ポインタ変数.関数も値として扱う。funcはベクトルの識別番号(ポインタ)を保存する
scores = [10, 20, 30]             // vec。ポインタ変数.順序のある並び。vecはベクトルの識別番号(ポインタ)を保存する
profile = ["name": "Koji", "hp": 100]  // vec。名前付きのまとまり。
mage1 = mage //obj. ポインタ変数.objも値として扱う.関数･配列と同じように識別番号(ポインタ)を保存する
```

```lig
// 未定義の名前は参照(処理)した時点で Error。
print(unknown) //この時点でエラー
unknown = 3 //このように, 後で定義されていてもエラーとなる.
```


### 配列について

= の左で配列の要素(名前[なにか]の形)を指定すると、それは配列の要素の書き換えになる. 普通のラベル付けの=とは異なる.
処理としては以下の通り
```lig
a = [1, 2, 3] //[1,2,3]のベクトルのポインタがaに保存される **これが配列の定義文**
a[1] = 3 //aのポインタの指すベクトルの1番目を3に変える
p = a //aに保存されたポインタの値をpに移す
p[2] = 3 //pのポインタの指すベクトル(aの指すベクトルと同じ)の1番目を3に変える
```

### 関数について
そもそも関数の名前はポインタ変数であり, その処理内容が保存されている場所のポインタが保存されている.
```lig
function f() //**これが関数の定義文**
    print("Hello, world!")
```
上の場合, fはポインタ変数であり, 関数本体(関数の処理の内容)が記憶されている場所のポインタを保存している 
処理としては以下の通り
```lig
function f() //**これが関数の定義文**
    print("Hello, world!")
f() //f二保存されたポインタの指し示す処理(print("Hello, world!"))が呼ばれる.
a = f //fに保存されたポインタの値をaに移す
a() //aのポインタの指すベクトル(fの指すベクトルと同じ)を呼び出す
```

### オブジェクトについて
詳しくはオブジェクトのセクションで説明するが...

= の左側で｢名前.なにか｣ を指定するとそれはオブジェクトの変数の中身の書き換えとして処理される.普通のラベル付けの=とは異なる
```lig
object People{
People(num) as (x) //コンストラクタはprivateともpublicとも違うので,一番外側で定義する.
    hp = x //↑の関係で, hpを事前に参照することになるが, ｢実際に処理が行われたときにxが定義されていなければエラーとなる｣だけなので問題ない
private:
public:
    vec hp
}
people1 = People(100) //Peopleを設計図に初期値100のインスタンスが作られる.そのポインタがpeople1に保存される **これがオブジェクトの定義文**
people1.hp = 30 //people1のポインタの指す先のインスタンスのhpが30に変わる.
```
### 上記3つ以外(ラベル付けの変数)について

内部的にはこれらも(配列や関数などとは処理の仕方が異なるものの)ポインタ変数である
```lig
a = 3 //3が保存されている場所のポインタをaに保存している.
name = "taro" //"taro" が保存されている場所のポインタをnameに保存している
```

これで理解できるならそれでいいが, おそらくラベル付けと理解したほうが理解しやすい

それに, = によって期待される処理が異なるので, ｢ベクトル･オブジェクト･関数の変数｣とは異なる処理を持つ変数であるというのは忘れてはいけない.

## 3. 変数･関数･演算子などの見える範囲
### そもそも階層とは
階層は関数･ファイル･for･loopによって作られるブロックのことである.

ifは階層を分けない.
```lig
//ここと
if x < 4
    //ここは同じ階層
```

よって｢あるものが定義された階層｣とは ｢あるものの定義文がある関数･ファイル･for･loopの直下｣のことである.

#### そもそも定義文とは
###### ラベル付けの変数
ligではラベル付けの変数は=で代入されるたびに,新しく定義されるイメージである.

```lig
rate = 3
rate = 4 //値3のrateは一度削除されて, 新しく値4のrateが定義されるイメージ
```

##### ポインタ変数

```
b = arr
```
こういったものはポインタ変数の中身を定義しているだけである.

そのため, これらはベクトルやオブジェクトの定義分ではない.

ポインタの指し示すベクトルやオブジェクトの性質を変えたければ, ベクトルやオブジェクトが作られた階層(詳しくはセクション2の配列･オブジェクト･関数についての定義文を参照)を考えなければならない.

---

### 演算子
どの階層でも参照できる.
import先も同様である.そのため, 名前の被りはエラーとなる.

### 関数
(いまのところ)演算子と同様に扱う.

**注意点としては, 関数名･引数がどちらも一致して初めて同じ演算子･関数として処理される.**


### 変数
#### 読める範囲

上位の階層の変数を読める。

```lig
rate = 2

function doubled(num) as (price)
    return price * rate  
```


下位の階層の変数は読めない

```lig
function f()
    rate = 3
//print(rate) これはエラー  
```

### 書き込める(=上書き定義できる)範囲


>定義された階層のなかでは(わざわざ書くまでもない規則だが)(他の言語同様)重ねて定義でき, 上書きされる
>```lig
>rate = 3
>rate = 4 //rateを新しく定義できるが, 値3のrateはこの時点でもういない
>```
>これが他の階層でできるかどうか ということである.


下位の変数は上書き定義できない(書き込めない).しかし,同じ名前で定義はできる. 下位では下位の変数が優先されるだけである.

```lig
function f()
    a = 3
    print(a)

a = 4 //このaは値3のaと別物としてカウントされる.そのため, 値3のaは影響を受けず, また関数fの中ではその内部の変数(値3のa)が優先されるので
f() //これの出力結果は3である.
```

上の例からわかると思うが定義された階層の中にある階層の中では上書きして定義できない.
また, ブロック内側でブロック外側にある変数へ書き込もうとすれば新しい変数として定義され, それによって外側の変数を参照する手段がなくなる.
```lig
rate = 4
    function f()
        rate = 5 //これは別にできる. (エラーとはならない)
        print(rate) //出力は5. このように,rateと書けば内側のrateが優先されるので, この関数内で値4のrateを参照するすべは｢rate = 5｣のせいでなくなる.
```
```lig
rate = 4
    function f()
        rate = rate + rate //これも別にできる. rate(内側) = rate(外側) + rate(外側)
        print(rate) //出力は8 print(rate(内側))
```





### 配列･辞書(ベクトル)の書き込み
```lig
a[1] = 3
b["abc"] = 3
```
これ

これについては, 定義分と同じ階層なら読み書きできるけど, 上位の階層では読み書きできないし, 下位の階層では読みしかできない.

### インスタンスへの書き込み
```lig
teki.hp = 3
```
これ

これについては,インスタンスを参照できる階層では公開された変数を読み書きできる.



## 4. 関数

```lig
function twice(num) as (value) //引数の型を先に並べ、呼び名を as の後ろに書く。
    return value * 2

function twice(str) as (value)
    return value + value

print(twice(3))                    // 6
print(twice("ha"))                 // haha

```

同じ関数名でも、引数の型の並びが違えば別の定義を置ける。

```lig
function fib(num) as (n)
    return fib(n - 1) + fib(n - 2)

fib(0) = 0                        // 入力が 0 のときの答え。必ず本体の後に書く 後ろに書かないとエラー
fib(1) = 1                        // 入力が 1 のときの答え。必ず本体の後に書く 後ろに書かないとエラー

function apply(func, num) as (action, input)
    return action(input)

evaluate = fib
tools := ["run": evaluate]
print(apply(tools["run"], 6))      // 8
```

## 5. 演算子と比較

```lig
operator (num) plus (num) as (left, right)
    return left + right

operator (str) plus (str) as (left, right)
    return left + right

comparison (num) lt (num) as (left, right)
    return left < right

print(2 plus 3)                   // 5
print("a" plus "b")               // ab
print(1 lt 2 lt 3)                // true

// plus の置き方は中置きだけ。同じ名前に前置きや後置きを兼ねさせない。
// 置き方が同じなら、引数の型を変えて定義できる。
// 比較は comparison で定義し、連鎖して書ける。
// 特定の入力に対する演算を定めたいときは、演算子の本体に if を書く。
// 関数の fib(0) = 0 に当たる形は演算子には設けない。
```

## 6. 制御構文

```lig
remaining = 2
if remaining > 0 and not false
    while remaining > 0
        remaining = remaining - 1

print(remaining)                  // 0

item = 99
for item in [1, 2, 3] //この文はエラーではない。　forのある関数（外側の階層）内で定義されている変数と同名の変数も、定義できる。
                       //ただし、外側の変数は参照する手段がなくなる
    print(item) //これは外側の変数ではなくforで巡回している要素を示すitemを参照する
//    item = 3 この文は別に大丈夫だが,　外側の変数を書き込んでいるわけではない.

print(item) //このitemはforの中のitemとは別物なので、出力は99

for i in [1, 2, 3]
    print(i)                   // 1、2、3を順に出力。
//print(i)                       // この文はエラー。for の i はブロックの中だけ。
i = 3  //forのiはforの中でのみ有効なので、このiとforのiは関係ない
print(i) //こっちのprint(i)は有効。↑で定義されているから


if true //これはok
if 0 //これは許可されていない
// if、while、and、or、not の条件や入力は bool。
// 数値を真偽値として読む規則は設けない。
```

## 7. オブジェクトと継承

```lig
object Hero {
    private: //この中の変数や関数はプライベートで、このオブジェクトの外からは読み書きできない
        num abc
    public: //この中の変数や関数はパブリック。外から読み書きできる（そもそも関数へ書き込む方法はないため、関数は読みだけできる）
        num hp                        // 外から読んだり書いたりできる箱。objの変数は普通の変数(ラベル)とは違うため(詳細は↓), 所属する集合をnum str func obj bool vecの中から定義する.

        function Hero(num) as (initial)
             hp = initial              

        function damage(num) as (amount)
             hp -= amount
}

object Mage from Hero {
    public:
        obj aaa
        @override
        function damage(num) as (amount)
            super.damage(amount / 2)  // 同じ Mage に対して Hero の damage を使う。
//super.なんとか　で親の関数を呼べる。
}
/*
イメージとしてはこう
object Mage {
    private:
        abc //privateも継承される

    public:
        num hp                        // 外から読んだり書いたりできる箱。
        obj aaa
        function Mage(num) as (initial)
            hp = initial             

        function damage(num) as (amount)//↓のオーバーライドのせいで、この関数は外からは呼べなくなった。（中からはsuper.damageで呼べる）
            hp -= amount

        @override
        function damage(num) as (amount)
            super.damage(amount / 2)  // ↑の damage() を使う。
}
*/

mage := Mage(100)                 // Mage のインスタンスを作り、固有の名前 mage を定義する。
mage.damage(10)
print(mage.hp)                    // 95

//mage.abc = 3 これはエラー

mage2 := objcopy(mage)             // mageのインスタンスをコピーした新しいインスタンスを作って、mage2 と名付ける。
temp = mage                       // mageにtemp というラベルを付ける。
temp.hp = 3                       // mageのhpに書き込む
//temp.hp = "abc" Mageのhpはnum指定なのでstrは入らないのでここでエラー
//インスタンスのパブリック変数は=の左辺にこれる。
//これは普段のラベル付の=とは異なり、値を更新する=となるので区別する。
//同様に配列や辞書のa[1] b["hp"]も=の左辺にくることができ、これらもラベル付けの=とは異なる意味合いの=である
//インスタンスのパブリック変数を指定するときは.がつくので区別可能だと思う
//配列や辞書も[なにかしら]があるから区別可能
print(mage.hp)                    // 3
print(mage2.hp)                   // 95 objcopyで変数の中の値もコピーされる

mage.aaa = mage2 //mage2の識別子がコピーされる.mage2自体はコピーされない
mage.aaa.hp = 3 //なので,こうすると,
print(mage2.hp) //出力は｢3｣となる 

//デストラクタは｢それが作られた階層(関数･forなど)が終了するとき｣(=オブジェクトがなくなるとき)に継承の逆順で呼ばれる.

// := は新しいオブジェクトの固有名を定義するときだけ使う。
// 一度定義した固有名を := で定義し直すことはできない。
// temp のような別名は、通常の名前と同じように = で付ける。
// インスタンスは関数に引数としても渡せる。
// private: で外から直接触れない箱を宣言する。
```

## 8. 失敗

### エラーとエラーメッセージ
```lig
//missingを定義していないとすると...
print(missing)                    // プログラムの誤りなので Error で停止。
print("after")                    // この行は実行されない。
```

エラーメッセージは↓のようになる
```text
Error: "missing" is not define
(line 1) print(missing)
```

```lig
// 上のように停止するときの終了コードは 1。
// 細かい文言と、誤りが複数ある場合の検出順序は未定。あまりこだわらずに, 分かる範囲で出力する感じ
```


### ファイルを読めなかったときに入出力関数が返す値
```lig
// 外部要因の失敗は値として受け取り、その後の処理を続けられる。
//io系関数は成功したら以下のようなベクトルを返す.
//["ok": true, "value": "Hello, world!"]
//失敗したら, 以下のようなベクトルを返す.
//["ok": false, "reason": "file not found"]

//よって下のように書ける
result = readfile("scores.txt")
if result["ok"]
    print(result["value"])
else
    print("could not read: " + result["reason"])
```

## 9. ファイル分割と名前の衝突
### importの書き方
```lig
// test3.lig
import "test1.lig", "test2.lig"
```
日本語のファイル名や空白･記号付きファイル名などに対応するために, strで指定する.

### 変数･ポインタ変数のみ, 外部から使う場合はexportを付ける必要がある.
関数やオブジェクト, 演算子などは今のところすべてインポートされる.

```lig
// test1.lig
export a = 2
```
```lig
// test2.lig
b = 3
```
```lig
// test3.lig
import "test1.lig", "test2.lig"
print(a) //2
//print(b) //これはエラー 参照できてない
```

### 他のファイルの定義と被ったとき


```lig
// rates.lig
export rate = 2
```

```lig
//main.lig
import "rates.lig"
rate = 3
// Errorではない. ファイル直下の変数と関数の中の変数の関係のように, ｢別ファイルの変数は読めるが書き込めない｣のだが,そもそも↓の原則のおかげで書き込むすべがない
//｢別ファイルの変数と被った場合, 別の変数として新たに定義され, 別ファイルの変数は使えなくなる.(そのファイル内で定義された変数が優先されるため)｣
//そのため,↓の出力は3 rate.ligのrateは参照されない
print(rate)
```

また, どのファイルから来たかや import 順で優先順位は付けない。そのためimportされるファイル同士で変数を始め関数やobjや演算子などの名前が被っていたらエラー


## 10. 今後の検討

```lig
// 標準ライブラリの詳細は stdlib.md で扱う予定。
// 自動メモ化の memo function と、一般の値を共有する Box / Ref は検討枠。
// 人が読むためのガイドも言語の一部として整備する。
```
