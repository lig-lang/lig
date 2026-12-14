# LIG 0.2 言語仕様案

各コードブロックは独立した例です。結果は行末のコメントに書きます。別ファイルが必要な例では、ファイル名をコメントで示します。

## 1. 読み方

```lig
// 決まりを足すときは、一文で説明できるか、例外が増えないか、
// 初めて読む人が書かれている場所から意味を判断できるかを確かめる。
// 隠れた優先順位や事前スキャンで式の読み方を決めない。

count = 2
count = count + 1
// 右辺を計算してから、結果に count というラベルを付け直す。
```

## 2. 値とベクトル

```lig
//ラベル付けにあたる変数の話
//箱にあたる変数の話はobject固有のものなので, objのセクションに書いてある
number = 42                       // num。整数と実数を扱う。
text = "hello"                    // str
ready = true                      // bool。値は true と false。
output = print                    // func。関数も値として扱う。
scores = [10, 20, 30]             // vec。順序のある並び。
profile = ["name": "Koji", "hp": 100]  // vec。名前付きのまとまり。
mage1 = mage //obj. objも値として扱う.関数と同じように識別番号を指す感じ

first = scores[1]                 // 10
hp = profile["hp"]                // 100

oldscores = scores
scores[1] = 99
print(oldscores[1])               // 10
print(scores[1])                  // 99

before = profile
profile["hp"] = 80
print(before["hp"])               // 100
print(profile["hp"])              // 80

// = の左で番号か名前を指定すると、その要素を置き換えたベクトルを作り、
// 元のベクトルのラベルを作った値に付け直す。
// コードのコメントは // から行末まで。関数や制御構文の本体は字下げする。
```

```lig
// 未定義の名前は参照した時点で Error。
// sym は設けない。
print(unknown) //この時点でエラー
unknown = 3 //このように, 後で定義されていてもエラーとなる.
```

```lig
// ベクトルの積の具体的な書き方と結果は検討中。
```

## 3. 名前の見える範囲

```lig
rate = 2

function doubled(num) as (price)
    return price * rate            // ファイル最上位の名前を読める。

function localrate()
    rate = 3                      // この関数だけの名前。
    return rate

print(doubled(8))                 // 16
print(localrate())                // 3
print(rate)                       // 2

// 通常の関数の中で名前に = を書くと、その関数のローカルになる。
// 外にある変数として読めるのは、ファイル最上位と import した変数。
// 入れ子の関数も外側の関数のローカル変数を捕まえない。
// 外のラベルを付け直す outer は設けない。
// 関数と演算子の定義はファイル内のどこからでも参照できる。
```

## 4. 関数

```lig
function twice(num) as (value)
    return value * 2

function twice(str) as (value)
    return value + value

print(twice(3))                    // 6
print(twice("ha"))                 // haha

// 引数の型を先に並べ、呼び名を as の後ろに書く。
// 同じ関数名でも、引数の型の並びが違えば別の定義を置ける。
```

```lig


function fib(num) as (n)
    return fib(n - 1) + fib(n - 2)

fib(0) = 0                        // 入力が 0 のときの答え。必ず本体の後に書く
fib(1) = 1                        // 入力が 1 のときの答え。本体の後に書く

function apply(func, num) as (action, input)
    return action(input)

evaluate = fib
tools = ["run": evaluate]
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
    print(item) //外側の変数は見ることができる
//    item = 3 この文はエラー　外側の変数は書き込みはできない。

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
//["ok": true, "result": "Hello, world!"]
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

### 外部から使う場合はexportを付ける必要がある.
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
// main1.lig
import "rates.lig"
print(rate)                       // 2
```

```lig
//main2.lig
import "rates.lig"
rate = 3
// Errorではない. ファイル直下の変数と関数の中の変数の関係のように, ｢別ファイルの変数は読めるが書き込めない｣のだが,そもそも↓の原則のおかげで書き込むすべがない
//｢別ファイルの変数と被った場合, 別の変数として新たに定義され, 別ファイルの変数は使えなくなる.(そのファイル内で定義された変数が優先されるため)｣
//そのため,↓の出力は3 rate.ligのrateは参照されない
print(rate)
```

### 階層と変数の有効範囲
```lig
//もう一度一般的に書き直す.
//定義された階層とは ｢定義された関数･ファイル･forの直下｣のことだとする.

//ifは階層を分けない.
//ここと
if x < 4
    //ここは同じ階層

//そもそも, ligでは(objの変数は特殊なので一旦脇においておくと)変数は=で代入されるたびに,新しく定義されるイメージである.
rate = 3
rate = 4 //値3のrateは一度削除されて, 新しく値4のrateが定義されるイメージ
//これを呼んで, ｢ラベルの変数｣である

//定義された階層のなかでは(わざわざ書くまでもない規則だが)(他の言語同様)重ねて定義できるが, 上書きされる
rate = 3
rate = 4 //rateを新しく定義できるが, 値3のrateはこの時点でもういない

//定義された階層の中にある階層の中では読めるが書けない
//というよりも, 書こうとすれば新しい変数として定義され, それによって外側の変数を参照する手段がなくなる.
rate = 4
    function f()
        rate = 5 //これは別にできる
        print(rate) //出力は5. このように,rateと書けば内側のrateが優先されるので, この関数内で値4のrateを参照するすべは｢rate = 5｣のせいでなくなる.

```

```lig
// 引数の型が異なる関数・演算子のオーバーロードは第4・5節を参照。
// どのファイルから来たかや import 順で優先順位は付けない。
//そのためimport同士で変数を始め関数やobjや演算子などの名前が被っていたらエラー
```

## 10. 今後の検討

```lig
// 標準ライブラリの詳細は stdlib.md で扱う予定。
// 自動メモ化の memo function と、一般の値を共有する Box / Ref は検討枠。
// 人が読むためのガイドも言語の一部として整備する。
```
