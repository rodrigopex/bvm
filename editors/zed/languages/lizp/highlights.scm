; Lizp highlighting over the Common Lisp grammar. Zed lets later patterns
; override earlier ones, so general captures come first.

(sym_lit) @variable
(comment) @comment
(block_comment) @comment
(num_lit) @number
(complex_num_lit) @number
(str_lit) @string
(char_lit) @string
(nil_lit) @constant.builtin
(kwd_lit) @property

["(" ")"] @punctuation.bracket
["'" "`" "," ",@"] @operator

; Calls: the first element of a list, and qualified native names anywhere.
(list_lit . (sym_lit) @function)
((sym_lit) @function
  (#match? @function "^[^&:.]+(\\.[^.]+)+$"))

; t, symbolic references (&feat.eth) and scalar types (u32, i32.max).
((sym_lit) @constant.builtin
  (#match? @constant.builtin "^[tT]$"))
((sym_lit) @variable.special
  (#match? @variable.special "^&"))
((sym_lit) @type
  (#match? @type "^(?i)(bool|void|[iu](8|16|32|64)|f32|f64|array|ref|string)(\\.(min|max))?$"))

; Operators in call position.
((list_lit . (sym_lit) @operator)
  (#match? @operator "^(?i)(\\+|-|\\*|/|=|/=|<|<=|>|>=|and|or|not)$"))

; Core forms in call position.
((list_lit . (sym_lit) @keyword)
  (#match? @keyword "^(?i)(behavior|vm|vm-trait|defnative|native|interface|entry-abi|defentry|defentry-default|on|defvar|defconst|defenum|deftype|defcomponent|component|import|use|as|if|let|progn|setf|when|dotimes|quote|quasiquote|unquote|splice)$"))

; Names introduced by declarations.
((list_lit . (sym_lit) @keyword . (sym_lit) @type)
  (#match? @keyword "^(?i)(behavior|vm|vm-trait)$"))
((list_lit . (sym_lit) @keyword . (sym_lit) @function)
  (#match? @keyword "^(?i)(defnative|native|defentry)$"))
((list_lit . (sym_lit) @keyword . (sym_lit) @variable)
  (#match? @keyword "^(?i)(defvar|defconst)$"))

; defun and defmacro have their own node in the Common Lisp grammar.
(defun_keyword) @keyword
(defun_header function_name: (_) @function)
(defun_header lambda_list: (list_lit (sym_lit) @variable.parameter))
