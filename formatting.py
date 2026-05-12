"""
formatting.py — Phase 8 Dictation Formatting Engine

Transforms spoken punctuation and formatting commands into actual text symbols.
"""

import re

# Dictionary of literal replacements.
FORMATTING_RULES = {
    # Whitespace
    r"\bnew line\b": "\n",
    r"\bnext line\b": "\n",
    r"\bnew paragraph\b": "\n\n",
    r"\btab key\b": "\t",
    
    # Symbols
    r"\bopen bracket\b": "[",
    r"\bclose bracket\b": "]",
    r"\bopen parenthesis\b": "(",
    r"\bclose parenthesis\b": ")",
    r"\bopen brace\b": "{",
    r"\bclose brace\b": "}",
    r"\bangle bracket\b": "<",
    r"\bclose angle bracket\b": ">",
    
    # Common code things
    r"\bequals sign\b": "=",
    r"\bplus sign\b": "+",
    r"\bminus sign\b": "-",
    r"\basterisk\b": "*",
    r"\bampersand\b": "&",
    r"\bpercent sign\b": "%",
    r"\bdollar sign\b": "$",
    r"\bhash tag\b": "#",
    r"\bhashtag\b": "#",
    r"\bat sign\b": "@",
    
    # Punctuation 
    r"\bcomma\b": ",",
    r"\bperiod\b": ".",
    r"\bfull stop\b": ".",
    r"\bquestion mark\b": "?",
    r"\bexclamation point\b": "!",
    r"\bexclamation mark\b": "!",
    r"\bcolon\b": ":",
    r"\bsemicolon\b": ";",
    r"\bdouble quote\b": '"',
    r"\bsingle quote\b": "'",
    
    # Markdown
    r"\bbullet point\b": "•",
}

def apply_formatting(text: str) -> str:
    if not text:
        return text
        
    formatted = text
    for pattern, replacement in FORMATTING_RULES.items():
        # Case insensitive replacement
        formatted = re.sub(pattern, replacement, formatted, flags=re.IGNORECASE)
    
    # Clean up weird spacing around newlines
    formatted = re.sub(r' +(\n+)', r'\1', formatted)
    formatted = re.sub(r'(\n+) +', r'\1', formatted)
    
    return formatted
