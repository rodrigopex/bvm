; Declarations in the outline: behaviors, machines, traits, natives, entries
; and variables. A default entry has no name of its own.

(list_lit
  .
  (sym_lit) @context
  .
  (sym_lit) @name
  (#match? @context "^(?i)(behavior|vm|vm-trait|defnative|native|defentry|on|defvar|defconst)$")) @item

(list_lit
  .
  (sym_lit) @name
  (#match? @name "^(?i)defentry-default$")) @item

(defun
  (defun_header
    keyword: (defun_keyword) @context
    function_name: (_) @name)) @item
