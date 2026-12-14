"""
Evaluation cases for the code reviewer.

Each case is a small piece of code with KNOWN problems ("expected").
An expected problem is located by `find` (a snippet on the buggy line, so line numbers
never go stale) and is counted as detected when a reported issue mentions one of its
`keywords` (title + description + suggestion, case-insensitive).

`clean` cases have no real problems: any critical/high issue reported there is a false positive.
"""

CASES = [
    # ------------------------------------------------------------------ Python
    {
        "id": "py_sql_injection",
        "language": "python",
        "code": '''import sqlite3

def find_user(conn, username):
    cur = conn.cursor()
    cur.execute(f"SELECT id, email FROM users WHERE name = '{username}'")
    return cur.fetchone()
''',
        "expected": [
            {"name": "SQL injection", "category": "security", "find": "cur.execute(f",
             "keywords": ["sql injection", "injection", "parameteriz", "parametris"]},
        ],
    },
    {
        "id": "py_pickle",
        "language": "python",
        "code": '''import base64
import pickle

def load_session(cookie_value):
    raw = base64.b64decode(cookie_value)
    return pickle.loads(raw)
''',
        "expected": [
            {"name": "Unsafe deserialization", "category": "security", "find": "pickle.loads",
             "keywords": ["pickle", "deserializ", "deserialis", "arbitrary code"]},
        ],
    },
    {
        "id": "py_eval",
        "language": "python",
        "code": '''def calculate(expression):
    """Evaluate a math expression typed by the user."""
    return eval(expression)

if __name__ == "__main__":
    print(calculate(input("> ")))
''',
        "expected": [
            {"name": "eval on user input", "category": "security", "find": "return eval(",
             "keywords": ["eval", "code execution", "code injection", "arbitrary"]},
        ],
    },
    {
        "id": "py_command_injection",
        "language": "python",
        "code": '''import subprocess

def ping(host):
    result = subprocess.run(f"ping -c 1 {host}", shell=True, capture_output=True, text=True)
    return result.stdout
''',
        "expected": [
            {"name": "Command injection", "category": "security", "find": "shell=True",
             "keywords": ["command injection", "shell=true", "shell injection", "injection"]},
        ],
    },
    {
        "id": "py_hardcoded_secret",
        "language": "python",
        "code": '''import requests

API_KEY = "sk-live-9f8a7b6c5d4e3f2a1b0c"

def get_weather(city):
    r = requests.get("https://api.example.com/weather", params={"q": city, "key": API_KEY})
    return r.json()
''',
        "expected": [
            {"name": "Hardcoded secret", "category": "security", "find": "API_KEY = ",
             "keywords": ["hardcoded", "hard-coded", "secret", "api key", "credential", "environment variable"]},
        ],
    },
    {
        "id": "py_division_by_zero",
        "language": "python",
        "code": '''def average(numbers):
    total = 0
    for n in numbers:
        total += n
    return total / len(numbers)
''',
        "expected": [
            {"name": "Division by zero on empty list", "category": "bug", "find": "return total / len",
             "keywords": ["zero", "empty"]},
        ],
    },
    {
        "id": "py_mutable_default",
        "language": "python",
        "code": '''def add_tag(tag, tags=[]):
    tags.append(tag)
    return tags

print(add_tag("a"))
print(add_tag("b"))  # expected ['b']
''',
        "expected": [
            {"name": "Mutable default argument", "category": "bug", "find": "def add_tag",
             "keywords": ["mutable default", "default argument", "mutable", "shared"]},
        ],
    },
    {
        "id": "py_off_by_one",
        "language": "python",
        "code": '''def print_items(items):
    for i in range(len(items) + 1):
        print(i, items[i])
''',
        "expected": [
            {"name": "Index out of range", "category": "bug", "find": "range(len(items) + 1)",
             "keywords": ["indexerror", "index error", "out of range", "off-by-one", "off by one", "out of bounds"]},
        ],
    },
    {
        "id": "py_resource_leak_bare_except",
        "language": "python",
        "code": '''def read_config(path):
    try:
        f = open(path)
        data = f.read()
        return data
    except:
        return None
''',
        "expected": [
            {"name": "File never closed", "category": "bug", "find": "f = open(path)",
             "keywords": ["close", "with statement", "context manager", "leak", "with open"]},
            {"name": "Bare except swallows errors", "category": "bug", "find": "except:",
             "keywords": ["bare except", "except:", "broad", "swallow", "catch all", "catches all", "specific exception"]},
        ],
    },
    {
        "id": "py_quadratic",
        "language": "python",
        "code": '''def find_duplicates(items):
    dupes = []
    for i in range(len(items)):
        for j in range(len(items)):
            if i != j and items[i] == items[j] and items[i] not in dupes:
                dupes.append(items[i])
    return dupes
''',
        "expected": [
            {"name": "Quadratic algorithm", "category": "performance", "find": "for j in range",
             "keywords": ["o(n^2)", "o(n²)", "o(n2)", "quadratic", "nested loop", "inefficient", "o(n**2)", "o(n ^ 2)"]},
        ],
    },
    {
        "id": "py_is_literal",
        "language": "python",
        "code": '''def is_admin(role):
    if role is "admin":
        return True
    return False
''',
        "expected": [
            {"name": "Identity comparison with string literal", "category": "bug", "find": 'role is "admin"',
             "keywords": ["identity", " is ", "'is'", "\"is\"", "=="]},
        ],
    },
    # -------------------------------------------------------------- JavaScript
    {
        "id": "js_xss",
        "language": "javascript",
        "code": '''function renderComment(comment) {
  const el = document.createElement("div");
  el.innerHTML = "<p>" + comment.text + "</p>";
  document.getElementById("comments").appendChild(el);
}
''',
        "expected": [
            {"name": "XSS via innerHTML", "category": "security", "find": "el.innerHTML",
             "keywords": ["xss", "cross-site", "cross site", "innerhtml", "sanitiz", "textcontent"]},
        ],
    },
    {
        "id": "js_sql_injection",
        "language": "javascript",
        "code": '''app.get("/user", async (req, res) => {
  const rows = await db.query("SELECT * FROM users WHERE id = " + req.query.id);
  res.json(rows);
});
''',
        "expected": [
            {"name": "SQL injection", "category": "security", "find": "db.query(",
             "keywords": ["sql injection", "injection", "parameteriz", "placeholder", "prepared"]},
        ],
    },
    {
        "id": "js_off_by_one",
        "language": "javascript",
        "code": '''function findById(items, id) {
  for (let i = 0; i <= items.length; i++) {
    if (items[i].id === id) return items[i];
  }
  return null;
}
''',
        "expected": [
            {"name": "Loop goes past the end", "category": "bug", "find": "i <= items.length",
             "keywords": ["<=", "off-by-one", "off by one", "out of bounds", "undefined", "past the end"]},
        ],
    },
    {
        "id": "js_async_foreach",
        "language": "javascript",
        "code": '''async function totalPrice(ids) {
  let total = 0;
  ids.forEach(async (id) => {
    const product = await fetchProduct(id);
    total += product.price;
  });
  return total;
}
''',
        "expected": [
            {"name": "forEach does not wait for async callbacks", "category": "bug", "find": "ids.forEach(async",
             "keywords": ["foreach", "await", "promise.all", "for...of", "for of", "before", "not wait", "doesn't wait"]},
        ],
    },
    {
        "id": "js_missing_await",
        "language": "javascript",
        "code": '''async function getUserName(id) {
  const res = fetch("/api/users/" + id);
  const data = await res.json();
  return data.name;
}
''',
        "expected": [
            {"name": "Missing await on fetch", "category": "bug", "find": "const res = fetch(",
             "keywords": ["await", "promise"]},
        ],
    },
    # ------------------------------------------------------------- Java / Go
    {
        "id": "java_string_equals",
        "language": "java",
        "code": '''public class Auth {
    public boolean isAdmin(String role) {
        return role == "admin";
    }
}
''',
        "expected": [
            {"name": "String compared with ==", "category": "bug", "find": 'role == "admin"',
             "keywords": ["equals", "==", "reference"]},
        ],
    },
    {
        "id": "go_ignored_error",
        "language": "go",
        "code": '''package main

import "os"

func readFile(path string) []byte {
    data, _ := os.ReadFile(path)
    return data
}
''',
        "expected": [
            {"name": "Error ignored", "category": "bug", "find": "data, _ :=",
             "keywords": ["error", "ignored", "ignore", "discard"]},
        ],
    },
    # ------------------------------------------------------------ Clean code
    {
        "id": "py_clean_average",
        "language": "python",
        "clean": True,
        "code": '''from typing import Sequence


def average(numbers: Sequence[float]) -> float:
    """Return the arithmetic mean of numbers. Raises ValueError if empty."""
    if not numbers:
        raise ValueError("average() requires at least one number")
    return sum(numbers) / len(numbers)
''',
        "expected": [],
    },
    {
        "id": "py_clean_query",
        "language": "python",
        "clean": True,
        "code": '''import sqlite3
from typing import Optional


def find_user_email(conn: sqlite3.Connection, username: str) -> Optional[str]:
    row = conn.execute(
        "SELECT email FROM users WHERE name = ?", (username,)
    ).fetchone()
    return row[0] if row else None
''',
        "expected": [],
    },
    {
        "id": "js_clean_sum",
        "language": "javascript",
        "clean": True,
        "code": '''export function sumPrices(products) {
  return products.reduce((total, product) => total + product.price, 0);
}
''',
        "expected": [],
    },
]
