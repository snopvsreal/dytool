/* Cảnh mẫu viết tay cho trang thử /made/math/lab (P1.1). Sau này (P1.3) dytool tự biên dịch cảnh từ kịch bản. */
(function (root) {
  "use strict";
  // mảnh: T = thường, B = toán tử 2 ngôi (\mathbin), R = quan hệ (\mathrel), O / C = ngoặc mở / đóng
  function T(id, tex, x) { return Object.assign({id: id, tex: tex}, x || {}); }
  function B(id, tex, x) { return Object.assign({id: id, tex: tex, role: "bin"}, x || {}); }
  function R(id, tex, x) { return Object.assign({id: id, tex: tex, role: "rel"}, x || {}); }
  function O(id, tex, x) { return Object.assign({id: id, tex: tex, role: "open"}, x || {}); }
  function C(id, tex, x) { return Object.assign({id: id, tex: tex, role: "close"}, x || {}); }
  function main(tokens, x) { return Object.assign({kind: "main", tokens: tokens}, x || {}); }
  function aside(tokens, x) { return Object.assign({kind: "aside", tokens: tokens}, x || {}); }

  var s0 = [T("a", "5x"), B("m1", "-"), T("b", "3"), R("eq", "="), T("c", "2x"), B("p1", "+"), T("d", "9")];

  var S = {};

  S.linear = {
    name: "Phương trình bậc nhất — chuyển vế đổi dấu (đủ bước + bước sai cố ý)",
    scene: {
      pin: {prompt: "Giải phương trình", tex: "5x-3=2x+9"},
      states: [
        {id: "s0", label: "Đề bài", lines: [main(s0)]},
        {id: "m1", label: "Nhiều bạn viết thế này…", hold: 1.6, lines: [main(s0), aside([
          T("wa", "5x", {from: ["a"]}), B("wp", "+", {from: ["p1"]}), T("wc", "2x", {from: ["c"]}),
          R("weq", "=", {from: ["eq"]}), T("wd", "9", {from: ["d"]}), B("wm", "-", {from: ["m1"]}),
          T("wb", "3", {from: ["b"]})], {tone: "bad"})], strike: [1], stamp: {text: "SAI", line: 1}},
        {id: "s1", label: "Chuyển vế — đổi dấu", dur: 1.2, hold: 1.4, emph: ["p1", "m1"], lines: [main([
          T("a", "5x"), B("p1", "-", {fx: "flip"}), T("c", "2x"), R("eq", "="), T("d", "9"),
          B("m1", "+", {fx: "flip"}), T("b", "3")])]},
        {id: "s2", label: "Thu gọn hai vế", lines: [main([
          T("x3", "3x", {from: ["a", "p1", "c"]}), R("eq", "="), T("v12", "12", {from: ["d", "m1", "b"]})])]},
        {id: "s3", label: "Chia hai vế cho 3", lines: [main([
          T("f1", "\\frac{3x}{3}", {from: ["x3"]}), R("eq", "="), T("f2", "\\frac{12}{3}", {from: ["v12"]})])]},
        {id: "s4", label: "Kết quả", emph: ["r"], lines: [main([
          T("xx", "x", {from: ["f1"]}), R("eq", "="), T("r", "4", {from: ["f2"]})])]},
        {id: "s5", label: "Thử lại", hold: 2, lines: [main([T("xx", "x"), R("eq", "="), T("r", "4")]), aside([
          T("k1", "5\\cdot 4-3"), R("k2", "="), T("k3", "17"), R("k4", "="), T("k5", "2\\cdot 4+9")], {tone: "good"})]}
      ]
    }
  };

  S.clone = {
    name: "Nhân phá ngoặc — 1 mảnh nhân bản thành 2 (clone + absorb)",
    scene: {
      pin: {prompt: "Giải phương trình", tex: "2(x-3)=8"},
      states: [
        {id: "s0", label: "Đề bài", lines: [main([T("k", "2"), O("o", "("), T("x", "x"), B("m", "-"), T("t", "3"),
          C("c", ")"), R("eq", "="), T("r", "8")])]},
        {id: "s1", label: "Nhân 2 vào từng số hạng", dur: 1.2, hold: 1.4, emph: ["kx", "six"], lines: [main([
          T("kx", "2x", {from: ["k", "x"]}), B("m", "-"), T("six", "6", {from: ["k", "t"]}), R("eq", "="), T("r", "8")])]},
        {id: "s2", label: "Chuyển vế — đổi dấu", dur: 1.1, lines: [main([
          T("kx", "2x"), R("eq", "="), T("r", "8"), B("m", "+", {fx: "flip"}), T("six", "6")])]},
        {id: "s3", label: "Chuyển 2 xuống mẫu", lines: [main([
          T("x2", "x", {from: ["kx"]}), R("eq", "="), T("fr", "\\frac{14}{2}", {from: ["r", "m", "six", "kx"]})])]},
        {id: "s4", label: "Kết quả", emph: ["v"], hold: 1.8, lines: [main([
          T("x2", "x"), R("eq", "="), T("v", "7", {from: ["fr"]})])]}
      ]
    }
  };

  S.merge = {
    name: "Chia hai vế — số 3 bay xuống làm mẫu (merge)",
    scene: {
      pin: {prompt: "Tìm x", tex: "3x=12"},
      states: [
        {id: "s0", label: "Đề bài", lines: [main([T("n", "3"), T("x", "x"), R("eq", "="), T("v", "12")])]},
        {id: "s1", label: "Chia hai vế cho 3", dur: 1.1, lines: [main([
          T("x", "x"), R("eq", "="), T("fr", "\\frac{12}{3}", {from: ["v", "n"]})])]},
        {id: "s2", label: "Kết quả", emph: ["r"], hold: 1.8, lines: [main([
          T("x", "x"), R("eq", "="), T("r", "4", {from: ["fr"]})])]}
      ]
    }
  };

  S.unary = {
    name: "Dấu âm 1 ngôi vs dấu trừ 2 ngôi (khoảng cách KaTeX)",
    scene: {
      pin: {prompt: "Giải phương trình", tex: "-3x+5=-(x-7)"},
      states: [
        {id: "s0", label: "Đề bài", lines: [main([T("u", "-"), T("a", "3x"), B("p", "+"), T("b", "5"), R("eq", "="),
          T("u2", "-"), O("o", "("), T("x", "x"), B("m", "-"), T("s", "7"), C("c", ")")])]},
        {id: "s1", label: "Bỏ ngoặc — đổi dấu bên trong", dur: 1.2, hold: 1.4, emph: ["m"], lines: [main([
          T("u", "-"), T("a", "3x"), B("p", "+"), T("b", "5"), R("eq", "="), T("u2", "-"), T("x", "x"),
          B("m", "+", {fx: "flip"}), T("s", "7")])]},
        {id: "s2", label: "Chuyển vế — đổi dấu", dur: 1.3, hold: 1.4, emph: ["u2", "p"], lines: [main([
          T("u", "-"), T("a", "3x"), B("u2", "+", {fx: "flip"}), T("x", "x"), R("eq", "="),
          T("s", "7"), B("p", "-", {fx: "flip"}), T("b", "5")])]},
        {id: "s3", label: "Thu gọn", lines: [main([T("l", "-2x", {from: ["u", "a", "u2", "x"]}), R("eq", "="),
          T("r", "2", {from: ["s", "p", "b"]})])]},
        {id: "s4", label: "Kết quả", emph: ["v"], hold: 1.8, lines: [main([T("xv", "x", {from: ["l"]}), R("eq", "="),
          T("v", "-1", {from: ["r", "l"]})])]}
      ]
    }
  };

  S.long = {
    name: "Biểu thức dài — tự thu nhỏ vừa khung trước khi đo",
    scene: {
      pin: {prompt: "Rút gọn rồi giải", tex: "3(2x-5)-4(x+1)+\\frac{x-2}{3}=7x-2(3-x)+10-\\frac{5x+1}{6}"},
      states: [
        {id: "s0", label: "Đề bài dài", hold: 1.6, lines: [main([
          T("a", "3(2x-5)"), B("m1", "-"), T("b", "4(x+1)"), B("p1", "+"), T("c", "\\frac{x-2}{3}"), R("eq", "="),
          T("d", "7x"), B("m2", "-"), T("e", "2(3-x)"), B("p2", "+"), T("f", "10"), B("m3", "-"),
          T("g", "\\frac{5x+1}{6}")])]},
        {id: "s1", label: "Quy đồng mẫu 6", dur: 1.2, hold: 1.6, lines: [main([
          T("a", "18(2x-5)"), B("m1", "-"), T("b", "24(x+1)"), B("p1", "+"), T("c", "2(x-2)"), R("eq", "="),
          T("d", "42x"), B("m2", "-"), T("e", "12(3-x)"), B("p2", "+"), T("f", "60"), B("m3", "-"),
          T("g", "(5x+1)")])]},
        {id: "s2", label: "Thu gọn", hold: 1.8, lines: [main([T("l", "14x-118", {from: ["a", "m1", "b", "p1", "c"]}),
          R("eq", "="), T("r", "54x+23", {from: ["d", "m2", "e", "p2", "f", "m3", "g"]})])]}
      ]
    }
  };

  S.mental = {
    name: "Toán tư duy: 48 × 25 — mẹo chia 4 nhân 100",
    scene: {
      pin: {prompt: "Tính nhanh", tex: "48\\times 25=\\,?"},
      states: [
        {id: "s0", label: "Đề bài", lines: [main([T("a", "48"), B("t", "\\times"), T("b", "25")])]},
        {id: "s1", label: "25 = 100 : 4", dur: 1.1, emph: ["f"], lines: [main([
          T("a", "48"), B("t", "\\times"), T("f", "\\frac{100}{4}", {from: ["b"]})])]},
        {id: "s2", label: "Đổi chỗ: chia 4 trước", dur: 1.2, lines: [main([
          T("g", "\\frac{48}{4}", {from: ["a", "f"]}), B("t", "\\times"), T("h", "100", {from: ["f"]})])]},
        {id: "s3", label: "48 : 4 = 12", emph: ["i"], lines: [main([
          T("i", "12", {from: ["g"]}), B("t", "\\times"), T("h", "100")])]},
        {id: "s4", label: "Kết quả", emph: ["r"], hold: 1.8, lines: [main([
          T("r", "1200", {from: ["i", "t", "h"]})])]}
      ]
    }
  };

  root.MathFXSamples = S;
})(typeof window !== "undefined" ? window : this);
