/* SPDX-License-Identifier: Apache-2.0
 *
 * Optional native core of sailing_pdf's text layout.
 *
 * Each function mirrors its Python counterpart in paper_columnfix operation by
 * operation: IEEE doubles evaluated in the same order (build without floating-point
 * contraction), the same tie-breaking as Python's stable sorts and min()/max(), and
 * CPython's own character classes. Results are identical to the pure-Python path,
 * which remains the reference and the fallback. PDFium is called through function
 * addresses taken from pypdfium2's ctypes bindings; nothing links against it.
 *
 * Built with Py_LIMITED_API (setup.py), it uses only CPython's stable ABI, so one build
 * serves CPython 3.10 and every later version. It also builds against the full API.
 */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <structmember.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifndef Py_T_DOUBLE
#define Py_T_DOUBLE T_DOUBLE
#define Py_T_PYSSIZET T_PYSSIZET
#define Py_T_OBJECT_EX T_OBJECT_EX
#define Py_T_BOOL T_BOOL
#define Py_READONLY READONLY
#endif

#ifdef Py_LIMITED_API
/* The stable ABI has the function forms of these macros only. CPython 3.10 to 3.13 also
 * define the two PySequence_Fast ones under it (in terms of the others), so each macro is
 * undefined first: no redefinition warnings, and these function forms always apply. */
#undef PyList_GET_ITEM
#define PyList_GET_ITEM(op, i) PyList_GetItem(op, i)
#undef PyList_SET_ITEM
#define PyList_SET_ITEM(op, i, v) ((void)PyList_SetItem(op, i, v)) /* fresh lists only */
#undef PyList_GET_SIZE
#define PyList_GET_SIZE(op) PyList_Size(op)
#undef PyTuple_GET_ITEM
#define PyTuple_GET_ITEM(op, i) PyTuple_GetItem(op, i)
#undef PyTuple_SET_ITEM
#define PyTuple_SET_ITEM(op, i, v) ((void)PyTuple_SetItem(op, i, v)) /* fresh tuples only */
#undef PyTuple_GET_SIZE
#define PyTuple_GET_SIZE(op) PyTuple_Size(op)
#undef PySequence_Fast_GET_SIZE
#define PySequence_Fast_GET_SIZE(op) (PyList_Check(op) ? PyList_Size(op) : PyTuple_Size(op))
#undef PySequence_Fast_GET_ITEM
#define PySequence_Fast_GET_ITEM(op, i) \
    (PyList_Check(op) ? PyList_GetItem(op, i) : PyTuple_GetItem(op, i))
#undef PyUnicode_GET_LENGTH
#define PyUnicode_GET_LENGTH(op) PyUnicode_GetLength(op)
#undef PyUnicode_READ_CHAR
#define PyUnicode_READ_CHAR(op, i) PyUnicode_ReadChar(op, i)
#endif
#ifndef Py_SETREF
#define Py_SETREF(dst, src) \
    do { PyObject *old_ = (PyObject *)(dst); (dst) = (src); Py_DECREF(old_); } while (0)
#define Py_XSETREF(dst, src) \
    do { PyObject *old_ = (PyObject *)(dst); (dst) = (src); Py_XDECREF(old_); } while (0)
#endif
#ifndef Py_IS_TYPE
#define Py_IS_TYPE(ob, type) (Py_TYPE(ob) == (type))
#endif

/* ------------------------------------------------------ character classes */

/* CPython's own classes (str.isspace() and friends), as the pure-Python path sees
 * them. The stable ABI has no Py_UNICODE_IS*: there each code point is classified
 * once through the running interpreter's str methods, and the answer is kept. */
#ifdef Py_LIMITED_API
enum { CHAR_SPACE = 1, CHAR_PRINTABLE = 2, CHAR_DECIMAL = 4, CHAR_LOWER = 8, CHAR_KNOWN = 128 };
static unsigned char char_classes[0x110000];
static PyObject *class_methods[4]; /* "isspace", "isprintable", "isdecimal", "islower" */

static int char_class(Py_UCS4 c, int bit) {
    if (c > 0x10FFFF)
        return 0;
    unsigned char bits = char_classes[c];
    if (!bits) {
        PyObject *str = PyUnicode_FromOrdinal((int)c);
        if (!str)
            return 0; /* the error stays set and surfaces */
        bits = CHAR_KNOWN;
        for (int i = 0; i < 4; i++) {
            PyObject *answer = PyObject_CallMethodObjArgs(str, class_methods[i], NULL);
            if (!answer) {
                Py_DECREF(str);
                return 0;
            }
            if (answer == Py_True)
                bits |= (unsigned char)(1 << i);
            Py_DECREF(answer);
        }
        Py_DECREF(str);
        char_classes[c] = bits;
    }
    return (bits & bit) != 0;
}

static int is_space(Py_UCS4 c) { return char_class(c, CHAR_SPACE); }
static int is_printable(Py_UCS4 c) { return char_class(c, CHAR_PRINTABLE); }
static int is_decimal(Py_UCS4 c) { return char_class(c, CHAR_DECIMAL); }
static int is_lower(Py_UCS4 c) { return char_class(c, CHAR_LOWER); }
#else
static int is_space(Py_UCS4 c) { return Py_UNICODE_ISSPACE(c); }
static int is_printable(Py_UCS4 c) { return Py_UNICODE_ISPRINTABLE(c); }
static int is_decimal(Py_UCS4 c) { return Py_UNICODE_ISDECIMAL(c); }
static int is_lower(Py_UCS4 c) { return Py_UNICODE_ISLOWER(c); }
#endif

/* ------------------------------------------------------------------ Glyph */

typedef struct {
    PyObject_HEAD
    Py_ssize_t index;
    PyObject *chr;
    double x0, y0, x1, y1, cy;
    char upright;
} GlyphObject;

static PyTypeObject *GlyphType, *WordRunsType; /* created in PyInit__native */
static newfunc object_new; /* object.__new__ */
static PyObject *box_type = NULL, *paragraph_type = NULL; /* set by configure() */
static PyObject *names_box[4], *names_line[3], *names_paragraph[3]; /* interned field names */

/* An instance of a frozen dataclass built as its generated __init__ would (which
 * stores each field with object.__setattr__), without the per-field call overhead.
 * Falls back to calling the class when instances have no __dict__. */
/* Whether instances of the class have a __dict__ (type.__dictoffset__ != 0). */
static int has_instance_dict(PyObject *cls) {
#ifdef Py_LIMITED_API
    static PyObject *types[4];
    static int answers[4], next;
    for (int i = 0; i < 4; i++)
        if (types[i] == cls)
            return answers[i];
    PyObject *offset = PyObject_GetAttrString(cls, "__dictoffset__");
    if (!offset)
        return -1;
    Py_ssize_t value = PyLong_AsSsize_t(offset);
    Py_DECREF(offset);
    if (value == -1 && PyErr_Occurred())
        return -1;
    Py_INCREF(cls);
    Py_XSETREF(types[next], cls);
    answers[next] = value != 0;
    next = (next + 1) % 4;
    return value != 0;
#else
    return ((PyTypeObject *)cls)->tp_dictoffset != 0;
#endif
}

static PyObject *build(PyObject *cls, PyObject **names, PyObject **values, int count) {
    PyTypeObject *type = (PyTypeObject *)cls;
    int has_dict = has_instance_dict(cls);
    if (has_dict < 0)
        return NULL;
    if (!has_dict) {
        PyObject *args = PyTuple_New(count);
        if (!args)
            return NULL;
        for (int i = 0; i < count; i++) {
            Py_INCREF(values[i]);
            PyTuple_SET_ITEM(args, i, values[i]);
        }
        PyObject *result = PyObject_Call(cls, args, NULL);
        Py_DECREF(args);
        return result;
    }
    PyObject *empty = PyTuple_New(0);
    PyObject *obj = empty ? object_new(type, empty, NULL) : NULL;
    Py_XDECREF(empty);
    if (!obj)
        return NULL;
    for (int i = 0; i < count; i++)
        if (PyObject_GenericSetAttr(obj, names[i], values[i]) < 0) {
            Py_DECREF(obj);
            return NULL;
        }
    return obj;
}

static PyObject *make_box(double x0, double y0, double x1, double y1) {
    PyObject *values[4] = {PyFloat_FromDouble(x0), PyFloat_FromDouble(y0), PyFloat_FromDouble(x1),
                           PyFloat_FromDouble(y1)};
    PyObject *box = NULL;
    if (values[0] && values[1] && values[2] && values[3])
        box = build(box_type, names_box, values, 4);
    for (int i = 0; i < 4; i++)
        Py_XDECREF(values[i]);
    return box;
}

static PyObject *glyph_new(PyTypeObject *type, PyObject *args, PyObject *kwds) {
    static char *names[] = {"index", "char", "x0", "y0", "x1", "y1", "upright", NULL};
    Py_ssize_t index;
    PyObject *chr;
    double x0, y0, x1, y1;
    int upright = 1;
    if (!PyArg_ParseTupleAndKeywords(args, kwds, "nOdddd|p:Glyph", names, &index, &chr, &x0,
                                     &y0, &x1, &y1, &upright))
        return NULL;
    GlyphObject *self = (GlyphObject *)((allocfunc)PyType_GetSlot(type, Py_tp_alloc))(type, 0);
    if (!self)
        return NULL;
    self->index = index;
    Py_INCREF(chr);
    self->chr = chr;
    self->x0 = x0;
    self->y0 = y0;
    self->x1 = x1;
    self->y1 = y1;
    self->cy = (y0 + y1) / 2;
    self->upright = (char)upright;
    return (PyObject *)self;
}

static void glyph_dealloc(GlyphObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    Py_XDECREF(self->chr);
    ((freefunc)PyType_GetSlot(type, Py_tp_free))(self);
    Py_DECREF(type); /* instances of heap types hold their type */
}

static PyObject *glyph_reduce(GlyphObject *self, PyObject *unused) {
    return Py_BuildValue("(O(nOddddO))", Py_TYPE(self), self->index, self->chr, self->x0,
                         self->y0, self->x1, self->y1, self->upright ? Py_True : Py_False);
}

static PyMemberDef glyph_members[] = {
    {"index", Py_T_PYSSIZET, offsetof(GlyphObject, index), Py_READONLY, NULL},
    {"char", Py_T_OBJECT_EX, offsetof(GlyphObject, chr), Py_READONLY, NULL},
    {"x0", Py_T_DOUBLE, offsetof(GlyphObject, x0), Py_READONLY, NULL},
    {"y0", Py_T_DOUBLE, offsetof(GlyphObject, y0), Py_READONLY, NULL},
    {"x1", Py_T_DOUBLE, offsetof(GlyphObject, x1), Py_READONLY, NULL},
    {"y1", Py_T_DOUBLE, offsetof(GlyphObject, y1), Py_READONLY, NULL},
    {"cy", Py_T_DOUBLE, offsetof(GlyphObject, cy), Py_READONLY, NULL},
    {"upright", Py_T_BOOL, offsetof(GlyphObject, upright), 0, NULL},
    {NULL},
};

static PyObject *glyph_bbox(GlyphObject *self, void *closure) {
    if (!box_type) {
        PyErr_SetString(PyExc_RuntimeError, "_native.configure() was not called");
        return NULL;
    }
    return make_box(self->x0, self->y0, self->x1, self->y1);
}

static PyGetSetDef glyph_getset[] = {
    {"bbox", (getter)glyph_bbox, NULL, NULL, NULL},
    {NULL},
};

static PyMethodDef glyph_methods[] = {
    {"__reduce__", (PyCFunction)glyph_reduce, METH_NOARGS, NULL},
    {NULL},
};

static PyType_Slot glyph_slots[] = {
    {Py_tp_dealloc, (void *)glyph_dealloc},
    {Py_tp_doc, (void *)"A visible character: char-array index, text and visible-page box."},
    {Py_tp_members, glyph_members},
    {Py_tp_getset, glyph_getset},
    {Py_tp_methods, glyph_methods},
    {Py_tp_new, (void *)glyph_new},
    {0, NULL},
};

static PyType_Spec glyph_spec = {
    "sailing_pdf.paper_columnfix.Glyph", sizeof(GlyphObject), 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE | Py_TPFLAGS_IMMUTABLETYPE, glyph_slots,
};

#define G(o) ((GlyphObject *)(o))

static int check_glyphs(PyObject *list) {
    if (!PyList_Check(list)) {
        PyErr_SetString(PyExc_TypeError, "expected a list of glyphs");
        return -1;
    }
    Py_ssize_t n = PyList_GET_SIZE(list);
    for (Py_ssize_t i = 0; i < n; i++)
        if (!PyObject_TypeCheck(PyList_GET_ITEM(list, i), GlyphType)) {
            PyErr_SetString(PyExc_TypeError, "expected native glyphs");
            return -1;
        }
    return 0;
}

/* ------------------------------------------------------------- WordRuns */

/* TextLine._groups as the native core builds it: the line's words as runs of one
 * glyph array. It behaves as the tuple of glyph tuples it stands for (len, indexing,
 * iteration; pickles and copies as that tuple) without a tuple per word. It holds
 * only native glyphs, which the cyclic GC does not track, so it stays out of the GC
 * too: lines are the bulk of what a document's results keep alive. */
typedef struct {
    PyObject_VAR_HEAD /* ob_size: glyph count */
    Py_ssize_t words;
    Py_ssize_t *starts; /* words + 1 offsets into glyphs */
    PyObject *glyphs[1];
} WordRunsObject;

static void word_runs_dealloc(WordRunsObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    for (Py_ssize_t i = 0; i < Py_SIZE(self); i++)
        Py_XDECREF(self->glyphs[i]);
    PyMem_Free(self->starts);
    ((freefunc)PyType_GetSlot(type, Py_tp_free))(self);
    Py_DECREF(type);
}

static Py_ssize_t word_runs_length(WordRunsObject *self) {
    return self->words;
}

static PyObject *word_runs_item(WordRunsObject *self, Py_ssize_t w) {
    if (w < 0 || w >= self->words) {
        PyErr_SetString(PyExc_IndexError, "word index out of range");
        return NULL;
    }
    Py_ssize_t start = self->starts[w], n = self->starts[w + 1] - start;
    PyObject *word = PyTuple_New(n);
    if (!word)
        return NULL;
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *g = self->glyphs[start + i];
        Py_INCREF(g);
        PyTuple_SET_ITEM(word, i, g);
    }
    return word;
}

/* tuple(tuple(word) for word in self) */
static PyObject *word_runs_tuple(WordRunsObject *self) {
    PyObject *groups = PyTuple_New(self->words);
    if (!groups)
        return NULL;
    for (Py_ssize_t w = 0; w < self->words; w++) {
        PyObject *word = word_runs_item(self, w);
        if (!word) {
            Py_DECREF(groups);
            return NULL;
        }
        PyTuple_SET_ITEM(groups, w, word);
    }
    return groups;
}

static PyObject *word_runs_reduce(WordRunsObject *self, PyObject *unused) {
    PyObject *groups = word_runs_tuple(self);
    return groups ? Py_BuildValue("(O(N))", (PyObject *)&PyTuple_Type, groups) : NULL;
}

static PyObject *word_runs_repr(WordRunsObject *self) {
    PyObject *groups = word_runs_tuple(self);
    if (!groups)
        return NULL;
    PyObject *text = PyObject_Repr(groups);
    Py_DECREF(groups);
    return text;
}

static PyMethodDef word_runs_methods[] = {
    {"__reduce__", (PyCFunction)word_runs_reduce, METH_NOARGS, NULL},
    {NULL},
};

static PyType_Slot word_runs_slots[] = {
    {Py_tp_dealloc, (void *)word_runs_dealloc},
    {Py_tp_repr, (void *)word_runs_repr},
    {Py_sq_length, (void *)word_runs_length},
    {Py_sq_item, (void *)word_runs_item},
    {Py_tp_doc, (void *)"A line's words as runs of glyphs; behaves as a tuple of glyph tuples."},
    {Py_tp_methods, word_runs_methods},
    {0, NULL},
};

static PyType_Spec word_runs_spec = {
    "sailing_pdf._native.WordRuns", offsetof(WordRunsObject, glyphs), sizeof(PyObject *),
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_IMMUTABLETYPE, word_runs_slots,
};

/* ------------------------------------------------------------- helpers */

static void insertion_sort_doubles(double *v, Py_ssize_t n) {
    for (Py_ssize_t i = 1; i < n; i++) {
        double x = v[i];
        Py_ssize_t j = i;
        for (; j > 0 && x < v[j - 1]; j--)
            v[j] = v[j - 1];
        v[j] = x;
    }
}

/* In-place O(n log n) fallback for adversarial quickselect partitions. */
static void sift_doubles(double *v, Py_ssize_t root, Py_ssize_t n) {
    while (root < n / 2) {
        Py_ssize_t child = root * 2 + 1;
        if (child + 1 < n && v[child] < v[child + 1])
            child++;
        if (!(v[root] < v[child]))
            return;
        double t = v[root]; v[root] = v[child]; v[child] = t;
        root = child;
    }
}

static void heap_sort_doubles(double *v, Py_ssize_t n) {
    for (Py_ssize_t root = n / 2; root > 0; root--)
        sift_doubles(v, root - 1, n);
    for (Py_ssize_t end = n - 1; end > 0; end--) {
        double t = v[0]; v[0] = v[end]; v[end] = t;
        sift_doubles(v, 0, end);
    }
}

/* Three-way introselect: identical glyph heights must not take quadratic time. */
static double select_kth(double *v, Py_ssize_t n, Py_ssize_t k) {
    Py_ssize_t lo = 0, hi = n - 1;
    Py_ssize_t budget = n <= PY_SSIZE_T_MAX / 8 ? n * 8 : PY_SSIZE_T_MAX;
    while (hi - lo > 16) {
        if (hi - lo + 1 > budget) {
            heap_sort_doubles(v + lo, hi - lo + 1);
            return v[k];
        }
        budget -= hi - lo + 1;
        Py_ssize_t mid = lo + (hi - lo) / 2;
        /* Median of three as pivot, moved to v[hi]. */
        if (v[mid] < v[lo]) { double t = v[mid]; v[mid] = v[lo]; v[lo] = t; }
        if (v[hi] < v[lo]) { double t = v[hi]; v[hi] = v[lo]; v[lo] = t; }
        if (v[mid] < v[hi]) { double t = v[mid]; v[mid] = v[hi]; v[hi] = t; }
        double pivot = v[hi];
        Py_ssize_t first = lo, i = lo, last = hi;
        while (i <= last) {
            if (v[i] < pivot) {
                double t = v[i]; v[i] = v[first]; v[first] = t;
                first++; i++;
            } else if (v[i] > pivot) {
                double t = v[i]; v[i] = v[last]; v[last] = t;
                last--;
            } else {
                i++;
            }
        }
        if (k < first)
            hi = first - 1;
        else if (k > last)
            lo = last + 1;
        else
            return v[k];
    }
    insertion_sort_doubles(v + lo, hi - lo + 1);
    return v[k];
}

/* The k-th zero of values[0:n] in input order; values hold more than k zeros. */
static double nth_zero(const double *values, Py_ssize_t n, Py_ssize_t k) {
    for (Py_ssize_t i = 0; i < n; i++)
        if (values[i] == 0 && k-- == 0)
            return values[i];
    return 0.0; /* not reached */
}

/* statistics.median of n >= 1 doubles (reorders values). An order statistic, so
 * the value equals the sorted list's middle (or the mean of the two middles). */
static double median(double *values, Py_ssize_t n) {
    Py_ssize_t middle = n / 2;
    /* Equal doubles differ only as 0.0 and -0.0, which sorted() keeps in input order;
     * the selection does not, so with a -0.0 present a zero middle takes its sign from
     * the input order, read first. Zeros fill sorted positions [below, below + zeros). */
    int signed_zeros = 0;
    for (Py_ssize_t i = 0; i < n && !signed_zeros; i++)
        signed_zeros = values[i] == 0 && signbit(values[i]);
    int upper_zero = 0, lower_zero = 0;
    double upper_sign = 0.0, lower_sign = 0.0;
    if (signed_zeros) {
        Py_ssize_t below = 0, zeros = 0;
        for (Py_ssize_t i = 0; i < n; i++) {
            below += values[i] < 0;
            zeros += values[i] == 0;
        }
        upper_zero = below <= middle && middle < below + zeros;
        lower_zero = n % 2 == 0 && below < middle && middle - 1 < below + zeros;
        if (upper_zero)
            upper_sign = nth_zero(values, n, middle - below);
        if (lower_zero)
            lower_sign = nth_zero(values, n, middle - 1 - below);
    }
    double upper = select_kth(values, n, middle);
    if (upper_zero)
        upper = upper_sign;
    if (n % 2)
        return upper;
    double lower = values[0]; /* largest of values[0:middle], all <= upper */
    for (Py_ssize_t i = 1; i < middle; i++)
        if (values[i] > lower)
            lower = values[i];
    if (lower_zero)
        lower = lower_sign;
    return (lower + upper) / 2;
}

/* Ascending sort of doubles (merge sort; `buffer` holds n doubles). */
static void sort_doubles(double *v, Py_ssize_t n, double *buffer) {
    if (n <= 24) {
        insertion_sort_doubles(v, n);
        return;
    }
    Py_ssize_t half = n / 2;
    sort_doubles(v, half, buffer);
    sort_doubles(v + half, n - half, buffer);
    if (!(v[half] < v[half - 1]))
        return; /* already in order */
    memcpy(buffer, v, sizeof(double) * (size_t)half);
    Py_ssize_t i = 0, j = half, k = 0;
    while (i < half && j < n)
        v[k++] = v[j] < buffer[i] ? v[j++] : buffer[i++];
    while (i < half)
        v[k++] = buffer[i++];
}

static int one_of(PyObject *str, const Py_UCS4 *set, int count) {
    if (!PyUnicode_Check(str) || PyUnicode_GET_LENGTH(str) != 1)
        return 0;
    Py_UCS4 c = PyUnicode_READ_CHAR(str, 0);
    for (int i = 0; i < count; i++)
        if (c == set[i])
            return 1;
    return 0;
}

static const Py_UCS4 TRAILING[] = {',', '.', '!', '?', ';', ':', '%', ')', ']', '}'};
static const Py_UCS4 SPACES[] = {' ', '\t', 0xA0};

/* not _SPACES.isdisjoint(raw[start:stop]), the bounds those of a Python slice (negative
 * ones count from the end): glyph indices are not trusted to be char-array indices. */
static int raw_has_space(PyObject *raw, Py_ssize_t start, Py_ssize_t stop) {
    Py_ssize_t n = PyList_GET_SIZE(raw);
    if (start < 0 && (start += n) < 0)
        start = 0;
    if (stop < 0 && (stop += n) < 0)
        stop = 0;
    for (Py_ssize_t k = start; k < stop && k < n; k++)
        if (one_of(PyList_GET_ITEM(raw, k), SPACES, 3))
            return 1;
    return 0;
}

/* 1 < current - previous <= 6 for any two indices (no overflow). */
static int near_step(Py_ssize_t previous, Py_ssize_t current) {
    size_t step = (size_t)current - (size_t)previous;
    return previous < current && 1 < step && step <= 6;
}

/* O& converter for a Settings count, an int of any size: beyond Py_ssize_t it saturates,
 * which no count or length reaches, so comparisons with it come out as Python's. */
static int clipped_size(PyObject *value, void *out) {
    Py_ssize_t size = PyNumber_AsSsize_t(value, NULL);
    if (size == -1 && PyErr_Occurred())
        return 0;
    *(Py_ssize_t *)out = size;
    return 1;
}

/* ---------------------------------------------------------- characters */

typedef int (*get_text_fn)(void *, int, int, unsigned short *);
typedef unsigned int (*get_unicode_fn)(void *, int);
typedef int (*loose_box_fn)(void *, int, float *);
typedef float (*char_angle_fn)(void *, int);

/* paper_columnfix._level_step */
static int level_step(GlyphObject *first, GlyphObject *second) {
    double dx = (second->x0 + second->x1 - first->x0 - first->x1) / 2;
    return dx > 0 && fabs(second->cy - first->cy) <= 0.15 * dx + 0.1;
}

/* paper_columnfix._level_neighbour */
static int level_neighbour(PyObject *glyphs, Py_ssize_t position) {
    Py_ssize_t n = PyList_GET_SIZE(glyphs);
    GlyphObject *glyph = G(PyList_GET_ITEM(glyphs, position));
    for (int side = -1; side <= 1; side += 2) {
        Py_ssize_t k = position + side;
        if (k < 0 || k >= n)
            continue;
        GlyphObject *other = G(PyList_GET_ITEM(glyphs, k));
        Py_ssize_t step = other->index - glyph->index;
        if ((step < 0 ? -step : step) <= 2 &&
            (other->index < glyph->index ? level_step(other, glyph) : level_step(glyph, other)))
            return 1;
    }
    return 0;
}

/* characters(textpage, count, get_text, get_unicode, loose_box, char_angle, matrix, plain,
 *            width, height, max_width, max_height, bulk, rotation) -> (glyphs, chars)
 * As paper_columnfix._characters after the text page is open; addresses are ints. */
static PyObject *characters(PyObject *self, PyObject *args) {
    PyObject *page_obj, *text_obj, *unicode_obj, *box_obj, *angle_obj;
    PyTypeObject *glyph_type = GlyphType;
    int count, plain, bulk, rotation;
    double a, b, c, d, e, f, width, height, max_width, max_height;
    if (!PyArg_ParseTuple(args, "OiOOOO(dddddd)pddddpi", &page_obj, &count, &text_obj,
                          &unicode_obj, &box_obj, &angle_obj, &a, &b, &c, &d, &e, &f, &plain,
                          &width, &height, &max_width, &max_height, &bulk, &rotation))
        return NULL;
    char_angle_fn char_angle = (char_angle_fn)PyLong_AsVoidPtr(angle_obj);
    void *page = PyLong_AsVoidPtr(page_obj);
    get_text_fn get_text = (get_text_fn)PyLong_AsVoidPtr(text_obj);
    get_unicode_fn get_unicode = (get_unicode_fn)PyLong_AsVoidPtr(unicode_obj);
    loose_box_fn loose_box = (loose_box_fn)PyLong_AsVoidPtr(box_obj);
    if (PyErr_Occurred())
        return NULL;
    if (count < 0)
        count = 0;

    uint32_t *codes = PyMem_Malloc(sizeof(uint32_t) * ((size_t)count + 1));
    unsigned short *wide = PyMem_Malloc(sizeof(unsigned short) * ((size_t)count + 1));
    PyObject *glyphs = NULL, *chars = NULL, *turned = NULL, *empty = NULL;
    if (!codes || !wide) {
        PyErr_NoMemory();
        goto error;
    }
    int have_bulk = 0;
    if (bulk && count > 0 && get_text(page, 0, count, wide) == count + 1) {
        for (int i = 0; i < count; i++)
            codes[i] = wide[i];
        have_bulk = 1;
    }
    if (!have_bulk)
        for (int i = 0; i < count; i++)
            codes[i] = get_unicode(page, i);
    PyMem_Free(wide);
    wide = NULL;

    glyphs = PyList_New(0);
    chars = PyList_New(count);
    turned = PyList_New(0);
    empty = PyUnicode_FromStringAndSize("", 0);
    if (!glyphs || !chars || !turned || !empty)
        goto error;
    for (int i = 0; i < count; i++) {
        Py_INCREF(empty);
        PyList_SET_ITEM(chars, i, empty);
    }

    int have_last = 0;
    Py_ssize_t last_index = 0;
    double last_x0 = 0, last_x1 = 0, last_cy = 0;
    float rect[4]; /* FS_RECTF: left, top, right, bottom */
    int index = 0;
    while (index < count) {
        uint32_t code = codes[index];
        int start = index;
        index += 1;
        if (!(0 < code && code < 0xD800)) {
            if (0xD800 <= code && code <= 0xDBFF && index < count &&
                0xDC00 <= codes[index] && codes[index] <= 0xDFFF) {
                code = 0x10000 + ((code - 0xD800) << 10) + codes[index] - 0xDC00;
                index += 1;
            }
            if (!(0 < code && code <= 0x10FFFF) || (0xD800 <= code && code <= 0xDFFF))
                continue;
        }
        PyObject *ch = PyUnicode_FromOrdinal((int)code);
        if (!ch)
            goto error;
        PyList_SetItem(chars, start, ch); /* steals ch, releases the empty string */
        Py_UCS4 u = (Py_UCS4)code;
        if (is_space(u) || u == 0 || u == 0xFEFF || u == 0xFFFD ||
            !is_printable(u))
            continue;
        if (!loose_box(page, start, rect))
            continue;
        double left = rect[0], top = rect[1], right = rect[2], bottom = rect[3];
        if (!isfinite(left + bottom + right + top))
            continue;
        double xa, xb, ya, yb;
        if (plain) {
            xa = left + e;
            xb = right + e;
            ya = f - bottom;
            yb = f - top;
        } else {
            xa = a * left + c * bottom + e;
            xb = a * right + c * top + e;
            ya = b * left + d * bottom + f;
            yb = b * right + d * top + f;
        }
        double x0, x1, y0, y1;
        if (xa <= xb) { x0 = xa; x1 = xb; } else { x0 = xb; x1 = xa; }
        if (ya <= yb) { y0 = ya; y1 = yb; } else { y0 = yb; y1 = ya; }
        if (!(0 < x1 - x0 && x1 - x0 <= max_width && 0 < y1 - y0 && y1 - y0 <= max_height))
            continue;
        if (x1 < 0 || y1 < 0 || x0 > width || y0 > height)
            continue;
        double cy = (y0 + y1) / 2;
        int ask = x1 - x0 >= 0.7 * (y1 - y0);
        if (have_last) {
            if (!ask)
                ask = fabs(cy - last_cy) > 0.15 * fabs((x0 + x1) / 2 - (last_x0 + last_x1) / 2) + 0.1;
            if (ask && start - last_index <= 2) {
                double dx = (x0 + x1 - last_x0 - last_x1) / 2;
                ask = !(dx > 0 && fabs(cy - last_cy) <= 0.15 * dx + 0.1);
            }
        }
        if (ask) {
            PyObject *position = PyLong_FromSsize_t(PyList_GET_SIZE(glyphs));
            if (!position || PyList_Append(turned, position) < 0) {
                Py_XDECREF(position);
                goto error;
            }
            Py_DECREF(position);
        }
        GlyphObject *glyph = (GlyphObject *)PyType_GenericAlloc(glyph_type, 0);
        if (!glyph)
            goto error;
        glyph->index = start;
        glyph->chr = ch;
        Py_INCREF(ch);
        glyph->x0 = x0;
        glyph->y0 = y0;
        glyph->x1 = x1;
        glyph->y1 = y1;
        glyph->cy = cy;
        glyph->upright = 1;
        int failed = PyList_Append(glyphs, (PyObject *)glyph);
        Py_DECREF(glyph);
        if (failed < 0)
            goto error;
        have_last = 1;
        last_index = start;
        last_x0 = x0;
        last_x1 = x1;
        last_cy = cy;
    }
    PyMem_Free(codes);
    Py_DECREF(empty);
    {
        /* Resolve turn candidates as the Python loop over them does. */
        Py_ssize_t nturned = PyList_GET_SIZE(turned);
        for (Py_ssize_t t = 0; t < nturned; t++) {
            Py_ssize_t position = PyLong_AsSsize_t(PyList_GET_ITEM(turned, t));
            GlyphObject *glyph = G(PyList_GET_ITEM(glyphs, position));
            if (level_neighbour(glyphs, position))
                continue;
            double angle = (double)char_angle(page, (int)glyph->index);
            if (angle >= 0) {
                /* (math.degrees(angle) + rotation) % 360; the sum is never negative. */
                double visible = fmod((180.0 / 3.14159265358979323846) * angle + rotation, 360.0);
                glyph->upright = (char)(visible <= 15.0 || visible >= 360.0 - 15.0);
            }
        }
    }
    Py_DECREF(turned);
    return Py_BuildValue("(NN)", glyphs, chars);
error:
    PyMem_Free(codes);
    PyMem_Free(wide);
    Py_XDECREF(glyphs);
    Py_XDECREF(chars);
    Py_XDECREF(turned);
    Py_XDECREF(empty);
    return NULL;
}

/* -------------------------------------------------- reads_left_to_right */

static PyObject *reads_left_to_right(PyObject *self, PyObject *glyphs) {
    if (check_glyphs(glyphs) < 0)
        return NULL;
    Py_ssize_t n = PyList_GET_SIZE(glyphs);
    Py_ssize_t forward = 0, other = 0;
    for (Py_ssize_t i = 1; i < n; i++) {
        GlyphObject *p = G(PyList_GET_ITEM(glyphs, i - 1)), *q = G(PyList_GET_ITEM(glyphs, i));
        if (p->index == PY_SSIZE_T_MAX || q->index != p->index + 1)
            continue;
        double dx = (q->x0 + q->x1 - p->x0 - p->x1) / 2;
        double dy = q->cy - p->cy;
        if (fabs(dx) + fabs(dy) < 0.5)
            continue;
        if (dx > 0 && fabs(dy) <= 0.5 * dx)
            forward += 1;
        else if (!(dy > q->y1 - q->y0 && dx < -(q->x1 - q->x0)))
            other += 1;
    }
    return PyBool_FromLong((double)forward >= 0.6 * (double)(forward + other));
}

/* ------------------------------------------------------------ text_rows */

typedef struct {
    double primary, secondary;
    Py_ssize_t tie;
    PyObject *item;
} SortEntry;

/* split_upright(glyphs) -> (upright, turned); upright is `glyphs` itself when nothing is
 * turned. As [g for g in glyphs if g.upright] and its complement. */
static PyObject *split_upright(PyObject *self, PyObject *glyphs) {
    if (check_glyphs(glyphs) < 0)
        return NULL;
    Py_ssize_t n = PyList_GET_SIZE(glyphs), turned_count = 0;
    for (Py_ssize_t i = 0; i < n; i++)
        turned_count += !G(PyList_GET_ITEM(glyphs, i))->upright;
    if (!turned_count) {
        PyObject *none = PyList_New(0);
        return none ? Py_BuildValue("(ON)", glyphs, none) : NULL;
    }
    PyObject *upright = PyList_New(n - turned_count), *turned = PyList_New(turned_count);
    if (!upright || !turned) {
        Py_XDECREF(upright);
        Py_XDECREF(turned);
        return NULL;
    }
    Py_ssize_t u = 0, t = 0;
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *g = PyList_GET_ITEM(glyphs, i);
        Py_INCREF(g);
        if (G(g)->upright)
            PyList_SET_ITEM(upright, u++, g);
        else
            PyList_SET_ITEM(turned, t++, g);
    }
    return Py_BuildValue("(NN)", upright, turned);
}

/* Order by (primary, secondary, tie). tie is mostly the original position, which makes
 * it a total order; where it is an integer key instead (text_rows), entries equal in
 * all three keep their order, as the sort below is stable like Python's. */
static inline int entry_less(const SortEntry *x, const SortEntry *y) {
    if (x->primary < y->primary) return 1;
    if (y->primary < x->primary) return 0;
    if (x->secondary < y->secondary) return 1;
    if (y->secondary < x->secondary) return 0;
    return x->tie < y->tie;
}

static void sort_entries_with(SortEntry *v, Py_ssize_t n, SortEntry *buffer) {
    if (n <= 24) {
        for (Py_ssize_t i = 1; i < n; i++) {
            SortEntry x = v[i];
            Py_ssize_t j = i;
            for (; j > 0 && entry_less(&x, &v[j - 1]); j--)
                v[j] = v[j - 1];
            v[j] = x;
        }
        return;
    }
    Py_ssize_t half = n / 2;
    sort_entries_with(v, half, buffer);
    sort_entries_with(v + half, n - half, buffer);
    if (!entry_less(&v[half], &v[half - 1]))
        return; /* already in order: nearly sorted rows cost one pass */
    memcpy(buffer, v, sizeof(SortEntry) * (size_t)half);
    Py_ssize_t i = 0, j = half, k = 0;
    while (i < half && j < n)
        v[k++] = entry_less(&v[j], &buffer[i]) ? v[j++] : buffer[i++];
    while (i < half)
        v[k++] = buffer[i++];
}

/* Sort entries; -1 with MemoryError set if the merge buffer cannot be had. */
static int sort_entries(SortEntry *v, Py_ssize_t n) {
    if (n <= 24) {
        sort_entries_with(v, n, NULL);
        return 0;
    }
    SortEntry *buffer = PyMem_Malloc(sizeof(SortEntry) * (size_t)(n / 2 + 1));
    if (!buffer) {
        PyErr_NoMemory();
        return -1;
    }
    sort_entries_with(v, n, buffer);
    PyMem_Free(buffer);
    return 0;
}

static PyObject *text_rows(PyObject *self, PyObject *glyphs) {
    if (check_glyphs(glyphs) < 0)
        return NULL;
    Py_ssize_t n = PyList_GET_SIZE(glyphs);
    double *heights = PyMem_Malloc(sizeof(double) * (size_t)(n + 1));
    SortEntry *entries = PyMem_Malloc(sizeof(SortEntry) * (size_t)(n + 1));
    PyObject *rows = PyList_New(0), *row = NULL;
    if (!heights || !entries || !rows) {
        PyErr_NoMemory();
        goto error;
    }
    Py_ssize_t count = 0;
    for (Py_ssize_t i = 0; i < n; i++) {
        GlyphObject *g = G(PyList_GET_ITEM(glyphs, i));
        if (g->y1 - g->y0 >= 2)
            heights[count++] = g->y1 - g->y0;
        entries[i].primary = g->cy;
        entries[i].secondary = g->x0;
        entries[i].tie = i;
        entries[i].item = (PyObject *)g;
    }
    if (!count) {
        for (Py_ssize_t i = 0; i < n; i++) {
            GlyphObject *g = G(PyList_GET_ITEM(glyphs, i));
            if (g->y1 > g->y0)
                heights[count++] = g->y1 - g->y0;
        }
    }
    double typical = count ? median(heights, count) : 9.0;
    double scaled = typical * 0.38;
    double inner = 4.5 <= scaled ? 4.5 : scaled; /* min(4.5, scaled) keeps the first */
    double floor = fmax(0.1, fmin(1.8, typical * 0.5));
    double tolerance = floor >= inner ? floor : inner;
    if (sort_entries(entries, n) < 0)
        goto error;
    double mean = 0.0;
    Py_ssize_t members = 0;
    for (Py_ssize_t i = 0; i < n; i++) {
        double center = G(entries[i].item)->cy;
        if (row && fabs(center - mean) <= tolerance) {
            if (PyList_Append(row, entries[i].item) < 0)
                goto error;
            mean = (mean * (double)members + center) / (double)(members + 1);
            members += 1;
        } else {
            row = PyList_New(0);
            if (!row || PyList_Append(rows, row) < 0)
                goto error;
            Py_DECREF(row); /* rows holds it */
            if (PyList_Append(row, entries[i].item) < 0)
                goto error;
            mean = center;
            members = 1;
        }
    }
    /* Each row left to right: (x0, index), the index compared exactly (as the tie). */
    Py_ssize_t nrows = PyList_GET_SIZE(rows);
    for (Py_ssize_t r = 0; r < nrows; r++) {
        PyObject *items = PyList_GET_ITEM(rows, r);
        Py_ssize_t m = PyList_GET_SIZE(items);
        for (Py_ssize_t i = 0; i < m; i++) {
            GlyphObject *g = G(PyList_GET_ITEM(items, i));
            entries[i].primary = g->x0;
            entries[i].secondary = 0.0;
            entries[i].tie = g->index;
            entries[i].item = (PyObject *)g;
        }
        if (sort_entries(entries, m) < 0)
            goto error;
#ifdef Py_LIMITED_API
        /* PyList_SetItem releases the slot's old item: hold every item first. */
        for (Py_ssize_t i = 0; i < m; i++)
            Py_INCREF(entries[i].item);
        for (Py_ssize_t i = 0; i < m; i++)
            PyList_SetItem(items, i, entries[i].item); /* same objects, new order */
#else
        for (Py_ssize_t i = 0; i < m; i++)
            PyList_SET_ITEM(items, i, entries[i].item); /* same objects, new order */
#endif
    }
    PyMem_Free(heights);
    PyMem_Free(entries);
    return rows;
error:
    PyMem_Free(heights);
    PyMem_Free(entries);
    Py_XDECREF(rows);
    return NULL;
}

/* ---------------------------------------------------------- word groups */

/* Word starts in glyphs[start:end] (a left-to-right run), as _word_groups splits it at
 * spaces and wide gaps; returns the number of words, starts in `bounds`. */
static Py_ssize_t word_bounds(PyObject *glyphs, Py_ssize_t start, Py_ssize_t end, PyObject *raw,
                              double *scratch, Py_ssize_t *bounds) {
    Py_ssize_t count = 0;
    for (Py_ssize_t i = start; i < end; i++) {
        GlyphObject *g = G(PyList_GET_ITEM(glyphs, i));
        if (g->x1 > g->x0)
            scratch[count++] = g->x1 - g->x0;
    }
    double typical = (count ? median(scratch, count) : 5.0) * 0.85;
    double threshold = 2.8 >= typical ? 2.8 : typical;
    Py_ssize_t words = 0;
    bounds[words++] = start;
    GlyphObject *previous = G(PyList_GET_ITEM(glyphs, start));
    for (Py_ssize_t i = start + 1; i < end; i++) {
        GlyphObject *current = G(PyList_GET_ITEM(glyphs, i));
        int boundary = 0;
        if (!one_of(current->chr, TRAILING, 10)) {
            boundary = current->x0 - previous->x1 >= threshold;
            if (!boundary && near_step(previous->index, current->index))
                boundary = raw_has_space(raw, previous->index + 1, current->index);
        }
        if (boundary)
            bounds[words++] = i;
        previous = current;
    }
    bounds[words] = end;
    return words;
}

/* Groups of glyphs[start:end] (a left-to-right run) split at spaces and wide gaps. */
static PyObject *word_groups_range(PyObject *glyphs, Py_ssize_t start, Py_ssize_t end,
                                   PyObject *raw, double *scratch) {
    PyObject *groups = PyList_New(0);
    if (!groups)
        return NULL;
    if (end <= start)
        return groups;
    Py_ssize_t count = 0;
    for (Py_ssize_t i = start; i < end; i++) {
        GlyphObject *g = G(PyList_GET_ITEM(glyphs, i));
        if (g->x1 > g->x0)
            scratch[count++] = g->x1 - g->x0;
    }
    double typical = (count ? median(scratch, count) : 5.0) * 0.85;
    double threshold = 2.8 >= typical ? 2.8 : typical;
    PyObject *group = PyList_New(0);
    if (!group || PyList_Append(groups, group) < 0)
        goto error;
    Py_DECREF(group);
    GlyphObject *previous = G(PyList_GET_ITEM(glyphs, start));
    if (PyList_Append(group, (PyObject *)previous) < 0)
        goto error;
    for (Py_ssize_t i = start + 1; i < end; i++) {
        GlyphObject *current = G(PyList_GET_ITEM(glyphs, i));
        int boundary = 0;
        if (!one_of(current->chr, TRAILING, 10)) {
            boundary = current->x0 - previous->x1 >= threshold;
            if (!boundary && near_step(previous->index, current->index))
                boundary = raw_has_space(raw, previous->index + 1, current->index);
        }
        if (boundary) {
            group = PyList_New(0);
            if (!group || PyList_Append(groups, group) < 0)
                goto error;
            Py_DECREF(group);
        }
        if (PyList_Append(group, (PyObject *)current) < 0)
            goto error;
        previous = current;
    }
    return groups;
error:
    Py_DECREF(groups);
    return NULL;
}

static PyObject *word_groups(PyObject *self, PyObject *args) {
    PyObject *glyphs, *raw;
    if (!PyArg_ParseTuple(args, "O!O!", &PyList_Type, &glyphs, &PyList_Type, &raw))
        return NULL;
    if (check_glyphs(glyphs) < 0)
        return NULL;
    Py_ssize_t n = PyList_GET_SIZE(glyphs);
    double *scratch = PyMem_Malloc(sizeof(double) * (size_t)(n + 1));
    if (!scratch)
        return PyErr_NoMemory();
    PyObject *result = word_groups_range(glyphs, 0, n, raw, scratch);
    PyMem_Free(scratch);
    return result;
}

/* ---------------------------------------------------------------- lines */

/* " ".join of the words of glyphs[start:end] cut at `bounds`, built in one pass. */
#ifdef Py_LIMITED_API
static PyObject *line_text(PyObject *row, const Py_ssize_t *bounds, Py_ssize_t words) {
    Py_ssize_t start = bounds[0], end = bounds[words], length = words - 1;
    for (Py_ssize_t i = start; i < end; i++) {
        Py_ssize_t n = PyUnicode_GetLength(G(PyList_GET_ITEM(row, i))->chr);
        if (n < 0)
            return NULL;
        length += n;
    }
    if (length <= 0)
        return PyUnicode_FromStringAndSize("", 0);
    Py_UCS4 *buffer = PyMem_Malloc(sizeof(Py_UCS4) * (size_t)length);
    if (!buffer)
        return PyErr_NoMemory();
    Py_ssize_t at = 0;
    for (Py_ssize_t w = 0; w < words; w++) {
        if (w)
            buffer[at++] = ' ';
        for (Py_ssize_t i = bounds[w]; i < bounds[w + 1]; i++) {
            PyObject *c = G(PyList_GET_ITEM(row, i))->chr;
            Py_ssize_t n = PyUnicode_GetLength(c);
            if (n > 0 && !PyUnicode_AsUCS4(c, buffer + at, length - at, 0)) {
                PyMem_Free(buffer);
                return NULL;
            }
            at += n;
        }
    }
    const unsigned int one = 1;
    int order = *(const unsigned char *)&one ? -1 : 1; /* the buffer's (native) byte order */
    PyObject *text = PyUnicode_DecodeUTF32((const char *)buffer, (Py_ssize_t)sizeof(Py_UCS4) * at,
                                           "surrogatepass", &order);
    PyMem_Free(buffer);
    return text;
}
#else
static PyObject *line_text(PyObject *row, const Py_ssize_t *bounds, Py_ssize_t words) {
    Py_ssize_t start = bounds[0], end = bounds[words], length = words - 1;
    Py_UCS4 widest = ' ';
    for (Py_ssize_t i = start; i < end; i++) {
        PyObject *c = G(PyList_GET_ITEM(row, i))->chr;
        length += PyUnicode_GET_LENGTH(c);
        Py_UCS4 m = PyUnicode_MAX_CHAR_VALUE(c);
        if (m > widest)
            widest = m;
    }
    PyObject *text = PyUnicode_New(length, widest);
    if (!text)
        return NULL;
    int kind = PyUnicode_KIND(text);
    void *data = PyUnicode_DATA(text);
    Py_ssize_t at = 0;
    for (Py_ssize_t w = 0; w < words; w++) {
        if (w)
            PyUnicode_WRITE(kind, data, at++, ' ');
        for (Py_ssize_t i = bounds[w]; i < bounds[w + 1]; i++) {
            PyObject *c = G(PyList_GET_ITEM(row, i))->chr;
            for (Py_ssize_t k = 0; k < PyUnicode_GET_LENGTH(c); k++)
                PyUnicode_WRITE(kind, data, at++, PyUnicode_READ_CHAR(c, k));
        }
    }
    return text;
}
#endif

/* tuple(tuple(word) for word in words): TextLine._groups. */
static PyObject *group_tuples(PyObject *row, const Py_ssize_t *bounds, Py_ssize_t words) {
    PyObject *groups = PyTuple_New(words);
    if (!groups)
        return NULL;
    for (Py_ssize_t w = 0; w < words; w++) {
        PyObject *group = PyTuple_New(bounds[w + 1] - bounds[w]);
        if (!group) {
            Py_DECREF(groups);
            return NULL;
        }
        for (Py_ssize_t i = bounds[w]; i < bounds[w + 1]; i++) {
            PyObject *g = PyList_GET_ITEM(row, i);
            Py_INCREF(g);
            PyTuple_SET_ITEM(group, i - bounds[w], g);
        }
        PyTuple_SET_ITEM(groups, w, group);
    }
    return groups;
}

/* TextLine._groups for row[bounds[0]:bounds[words]] cut at `bounds`: WordRuns, or
 * glyph tuples when a glyph is a subclass instance (which the GC may track). */
static PyObject *line_groups(PyObject *row, const Py_ssize_t *bounds, Py_ssize_t words) {
    Py_ssize_t start = bounds[0], n = bounds[words] - start;
    for (Py_ssize_t i = 0; i < n; i++)
        if (!Py_IS_TYPE(PyList_GET_ITEM(row, start + i), GlyphType))
            return group_tuples(row, bounds, words);
    WordRunsObject *runs = PyObject_NewVar(WordRunsObject, WordRunsType, n);
    if (!runs)
        return NULL;
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *g = PyList_GET_ITEM(row, start + i);
        Py_INCREF(g);
        runs->glyphs[i] = g;
    }
    runs->words = words;
    runs->starts = PyMem_Malloc(sizeof(Py_ssize_t) * (size_t)(words + 1));
    if (!runs->starts) {
        Py_DECREF(runs);
        return PyErr_NoMemory();
    }
    for (Py_ssize_t w = 0; w <= words; w++)
        runs->starts[w] = bounds[w] - start;
    return (PyObject *)runs;
}

/* Lines share a visual row when their centres differ by at most ROW_CAP points and by at
 * most ROW_SHARE of the smaller line height: paper_columnfix._ROW_SHARE, _ROW_CAP. */
#define ROW_SHARE 0.15
#define ROW_CAP 0.5

/* Box.height: max(0.0, y1 - y0). */
static inline double box_height(double y0, double y1) {
    double height = y1 - y0;
    return 0.0 >= height ? 0.0 : height;
}

/* How far below the centre of a row's first line (height `first`) the centre of a line
 * of height `other` may lie: min(ROW_CAP, ROW_SHARE * min(first, other)), Python's min. */
static inline double row_limit(double first, double other) {
    double share = ROW_SHARE * (other < first ? other : first);
    return share < ROW_CAP ? share : ROW_CAP;
}

/* _row_keys: entries[0:m] are the lines of one text row left to right, keyed (y, x0),
 * heights[0:m] their box heights; key each line by the first line of its visual row
 * (_row_ends over the row in (y, x0) order). tmp holds m entries. */
static int row_keys(SortEntry *entries, const double *heights, Py_ssize_t m, SortEntry *tmp) {
    for (Py_ssize_t i = 0; i < m; i++) {
        tmp[i].primary = entries[i].primary;
        tmp[i].secondary = entries[i].secondary;
        tmp[i].tie = i; /* the position: sorted() over range(m) is stable */
        tmp[i].item = NULL;
    }
    if (sort_entries(tmp, m) < 0)
        return -1;
    for (Py_ssize_t start = 0, end; start < m; start = end) {
        double top = tmp[start].primary, height = heights[tmp[start].tie];
        for (end = start + 1; end < m; end++)
            if (tmp[end].primary - top > row_limit(height, heights[tmp[end].tie]))
                break;
        for (Py_ssize_t j = start + 1; j < end; j++) {
            entries[tmp[j].tie].primary = tmp[start].primary;
            entries[tmp[j].tie].secondary = tmp[start].secondary;
        }
    }
    return 0;
}

/* lines(rows, raw, line_gap_factor, maximum_gap, splits, gutter_gap, memo, Box, TextLine)
 * -> lines sorted by (y, x0), each visual row of a text row together and left to right,
 * as _get_lines. Boxes are of the configure()d Box class. */
static PyObject *lines(PyObject *self, PyObject *args) {
    PyObject *rows, *raw, *maximum_obj, *splits_obj, *memo, *box_class, *line_type;
    double factor, gutter_gap;
    if (!PyArg_ParseTuple(args, "O!O!dOOdO!OO", &PyList_Type, &rows, &PyList_Type, &raw,
                          &factor, &maximum_obj, &splits_obj, &gutter_gap, &PyDict_Type,
                          &memo, &box_class, &line_type))
        return NULL;
    if (!box_type) {
        PyErr_SetString(PyExc_RuntimeError, "_native.configure() was not called");
        return NULL;
    }
    int has_maximum = maximum_obj != Py_None;
    double maximum_gap = has_maximum ? PyFloat_AsDouble(maximum_obj) : 0.0;
    if (has_maximum && PyErr_Occurred())
        return NULL;
    PyObject *splits_seq = PySequence_Fast(splits_obj, "splits must be a sequence");
    if (!splits_seq)
        return NULL;
    Py_ssize_t nsplits = PySequence_Fast_GET_SIZE(splits_seq);
    double *splits = PyMem_Malloc(sizeof(double) * (size_t)(nsplits + 1));
    if (!splits) {
        Py_DECREF(splits_seq);
        return PyErr_NoMemory();
    }
    for (Py_ssize_t i = 0; i < nsplits; i++) {
        splits[i] = PyFloat_AsDouble(PySequence_Fast_GET_ITEM(splits_seq, i));
        if (PyErr_Occurred()) {
            Py_DECREF(splits_seq);
            PyMem_Free(splits);
            return NULL;
        }
    }
    Py_DECREF(splits_seq);

    Py_ssize_t nrows = PyList_GET_SIZE(rows), largest = 1;
    for (Py_ssize_t r = 0; r < nrows; r++) {
        PyObject *row = PyList_GET_ITEM(rows, r);
        if (check_glyphs(row) < 0) {
            PyMem_Free(splits);
            return NULL;
        }
        if (PyList_GET_SIZE(row) > largest)
            largest = PyList_GET_SIZE(row);
    }
    double *scratch = PyMem_Malloc(sizeof(double) * (size_t)(largest + 1));
    Py_ssize_t *cuts = PyMem_Malloc(sizeof(Py_ssize_t) * (size_t)(largest + 2));
    Py_ssize_t *bounds = PyMem_Malloc(sizeof(Py_ssize_t) * (size_t)(largest + 2));
    /* Lines in build order with their (y, x0) sort keys; memo holds the references. */
    Py_ssize_t nfound = 0, capacity = 64;
    SortEntry *found = PyMem_Malloc(sizeof(SortEntry) * (size_t)capacity);
    double *heights = PyMem_Malloc(sizeof(double) * (size_t)capacity); /* found's box heights */
    SortEntry *row_order = PyMem_Malloc(sizeof(SortEntry) * (size_t)(largest + 1));
    double largest_kept = -INFINITY; /* widest gap that did not end a line */
    if (!scratch || !cuts || !bounds || !found || !heights || !row_order) {
        PyErr_NoMemory();
        goto error;
    }
    for (Py_ssize_t r = 0; r < nrows; r++) {
        PyObject *row = PyList_GET_ITEM(rows, r);
        Py_ssize_t n = PyList_GET_SIZE(row);
        if (n == 0)
            continue;
        for (Py_ssize_t i = 0; i < n; i++) {
            GlyphObject *g = G(PyList_GET_ITEM(row, i));
            scratch[i] = g->x1 - g->x0;
        }
        double unit = median(scratch, n);
        double product = factor * unit;
        double split_gap = 20.0 >= product ? 20.0 : product;
        if (has_maximum && maximum_gap < split_gap)
            split_gap = maximum_gap;
        Py_ssize_t ncuts = 0;
        cuts[ncuts++] = 0;
        for (Py_ssize_t i = 1; i < n; i++) {
            GlyphObject *p = G(PyList_GET_ITEM(row, i - 1)), *q = G(PyList_GET_ITEM(row, i));
            double gap = q->x0 - p->x1;
            int cut = gap > split_gap;
            if (!cut && gap >= gutter_gap)
                for (Py_ssize_t s = 0; s < nsplits; s++)
                    if (p->x1 <= splits[s] + 10 && q->x0 >= splits[s] + 4) {
                        cut = 1;
                        break;
                    }
            if (cut)
                cuts[ncuts++] = i;
            else if (gap > largest_kept)
                largest_kept = gap;
        }
        cuts[ncuts] = n;
        Py_ssize_t row_start = nfound;
        for (Py_ssize_t k = 0; k < ncuts; k++) {
            Py_ssize_t start = cuts[k], end = cuts[k + 1];
            GlyphObject *first = G(PyList_GET_ITEM(row, start));
            GlyphObject *last = G(PyList_GET_ITEM(row, end - 1));
            double y0 = first->y0, x1 = first->x1, y1 = first->y1;
            for (Py_ssize_t i = start + 1; i < end; i++) {
                GlyphObject *g = G(PyList_GET_ITEM(row, i));
                if (g->y0 < y0) y0 = g->y0;
                if (g->x1 > x1) x1 = g->x1;
                if (g->y1 > y1) y1 = g->y1;
            }
            if (nfound == capacity) {
                capacity *= 2;
                SortEntry *grown = PyMem_Realloc(found, sizeof(SortEntry) * (size_t)capacity);
                if (!grown) {
                    PyErr_NoMemory();
                    goto error;
                }
                found = grown;
                double *taller = PyMem_Realloc(heights, sizeof(double) * (size_t)capacity);
                if (!taller) {
                    PyErr_NoMemory();
                    goto error;
                }
                heights = taller;
            }
            found[nfound].primary = (y0 + y1) / 2; /* TextLine.y */
            found[nfound].secondary = first->x0;   /* its bbox.x0 */
            found[nfound].tie = nfound;
            heights[nfound] = box_height(y0, y1);
            /* A contiguous slice of an x-ordered row is identified by its ends and length;
             * one int keeps the key out of the garbage collector (indices in [0, 2**21)). */
            Py_ssize_t length = end - start;
            int packed = (size_t)first->index < (1 << 21) && (size_t)last->index < (1 << 21) &&
                         length < (1 << 21);
            PyObject *key = packed ? PyLong_FromUnsignedLongLong(
                                         ((unsigned long long)first->index << 42) |
                                         ((unsigned long long)last->index << 21) |
                                         (unsigned long long)length)
                                   : Py_BuildValue("(nnn)", first->index, last->index, length);
            if (!key)
                goto error;
            PyObject *line = PyDict_GetItemWithError(memo, key); /* borrowed */
            if (!line && PyErr_Occurred()) {
                Py_DECREF(key);
                goto error;
            }
            if (line) {
                Py_DECREF(key);
                found[nfound++].item = line;
                continue;
            }
            Py_ssize_t words = word_bounds(row, start, end, raw, scratch, bounds);
            PyObject *text = line_text(row, bounds, words);
            PyObject *group_tuple = text ? line_groups(row, bounds, words) : NULL;
            PyObject *box = group_tuple ? make_box(first->x0, y0, x1, y1) : NULL;
            PyObject *values[3] = {text, box, group_tuple};
            line = box ? build(line_type, names_line, values, 3) : NULL;
            Py_XDECREF(text);
            Py_XDECREF(group_tuple);
            Py_XDECREF(box);
            int stored = line && PyDict_SetItem(memo, key, line) == 0;
            Py_XDECREF(line); /* the memo keeps it */
            Py_DECREF(key);
            if (!stored)
                goto error;
            found[nfound++].item = line;
        }
        /* A centre a hair lower must not put the right part of a visual row first. */
        if (nfound - row_start > 1 &&
            row_keys(found + row_start, heights + row_start, nfound - row_start, row_order) < 0)
            goto error;
    }
    if (!has_maximum && nsplits == 0) {
        /* A narrower split gap changes no line unless some kept gap exceeds it. */
        PyObject *value = PyFloat_FromDouble(largest_kept);
        if (!value || PyDict_SetItemString(memo, "largest_kept_gap", value) < 0) {
            Py_XDECREF(value);
            goto error;
        }
        Py_DECREF(value);
    }
    /* Sort by (y, x0), stable, as entries.sort(key=itemgetter(0)). */
    if (sort_entries(found, nfound) < 0)
        goto error;
    PyObject *result = PyList_New(nfound);
    if (!result)
        goto error;
    for (Py_ssize_t i = 0; i < nfound; i++) {
        Py_INCREF(found[i].item);
        PyList_SET_ITEM(result, i, found[i].item);
    }
    PyMem_Free(splits);
    PyMem_Free(scratch);
    PyMem_Free(cuts);
    PyMem_Free(bounds);
    PyMem_Free(found);
    PyMem_Free(heights);
    PyMem_Free(row_order);
    return result;
error:
    PyMem_Free(splits);
    PyMem_Free(scratch);
    PyMem_Free(cuts);
    PyMem_Free(bounds);
    PyMem_Free(found);
    PyMem_Free(heights);
    PyMem_Free(row_order);
    return NULL;
}

/* --------------------------------------------------------- column_split */

typedef struct {
    double x0, x1, y;
} Span;

static int read_box(PyObject *line, double *x0, double *y0, double *x1, double *y1) {
    PyObject *box = PyObject_GetAttr(line, names_line[1]);
    if (!box)
        return -1;
    double *slots[4] = {x0, y0, x1, y1};
    for (int i = 0; i < 4; i++) {
        PyObject *value = PyObject_GetAttr(box, names_box[i]);
        if (!value) {
            Py_DECREF(box);
            return -1;
        }
        *slots[i] = PyFloat_AsDouble(value);
        Py_DECREF(value);
        if (PyErr_Occurred()) {
            Py_DECREF(box);
            return -1;
        }
    }
    Py_DECREF(box);
    return 0;
}

/* len(text.strip()) */
static Py_ssize_t stripped_length(PyObject *text) {
    Py_ssize_t n = PyUnicode_GET_LENGTH(text), start = 0, end = n;
    while (start < end && is_space(PyUnicode_READ_CHAR(text, start)))
        start++;
    while (end > start && is_space(PyUnicode_READ_CHAR(text, end - 1)))
        end--;
    return end - start;
}

/* bisect.bisect_left over sorted doubles */
static Py_ssize_t bisect_left_doubles(const double *values, Py_ssize_t n, double value) {
    Py_ssize_t lo = 0, hi = n;
    while (lo < hi) {
        Py_ssize_t mid = (lo + hi) / 2;
        if (values[mid] < value)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo;
}

/* column_split(lines, page_width, min_chars, min_width_ratio, min_lines, pair_distance,
 *              pair_fraction, min_confidence, require_alignment) -> (split | None, confidence)
 * As paper_columnfix._column_split. */
static PyObject *column_split(PyObject *self, PyObject *args) {
    PyObject *lines_obj;
    double page_width, width_ratio, pair_distance, pair_fraction, min_confidence;
    Py_ssize_t min_chars, min_lines;
    int require_alignment;
    if (!PyArg_ParseTuple(args, "OdO&dO&dddp", &lines_obj, &page_width, clipped_size, &min_chars,
                          &width_ratio, clipped_size, &min_lines, &pair_distance, &pair_fraction,
                          &min_confidence, &require_alignment))
        return NULL;
    PyObject *seq = PySequence_Fast(lines_obj, "lines must be a sequence");
    if (!seq)
        return NULL;
    Py_ssize_t n = PySequence_Fast_GET_SIZE(seq);
    Span *eligible = PyMem_Malloc(sizeof(Span) * (size_t)(n + 1));
    double *work = PyMem_Malloc(sizeof(double) * (size_t)(n + 1));
    double *right_ys = PyMem_Malloc(sizeof(double) * (size_t)(n + 1));
    SortEntry *order = PyMem_Malloc(sizeof(SortEntry) * (size_t)(n + 1));
    PyObject *result = NULL;
    if (!eligible || !work || !right_ys || !order) {
        PyErr_NoMemory();
        goto done;
    }
    Py_ssize_t m = 0;
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *line = PySequence_Fast_GET_ITEM(seq, i);
        PyObject *text = PyObject_GetAttr(line, names_line[0]);
        if (!text)
            goto done;
        Py_ssize_t length = PyUnicode_Check(text) ? stripped_length(text) : 0;
        Py_DECREF(text);
        double x0, y0, x1, y1;
        if (read_box(line, &x0, &y0, &x1, &y1) < 0)
            goto done;
        double width = 0.0 >= x1 - x0 ? 0.0 : x1 - x0; /* Box.width: max(0.0, x1 - x0) */
        if (length >= min_chars && width >= page_width * width_ratio) {
            eligible[m].x0 = x0;
            eligible[m].x1 = x1;
            eligible[m].y = (y0 + y1) / 2;
            m++;
        }
    }
    if (m / 2 < min_lines) { /* len(eligible) < min_lines * 2, without overflow */
        result = Py_BuildValue("(Od)", Py_None, 0.0);
        goto done;
    }
    double splits[25];
    int nsplits = 0;
    for (int step = 0; step < 24; step++)
        splits[nsplits++] = page_width * (0.35 + 0.30 * step / 23.0);
    for (Py_ssize_t i = 0; i < m; i++) {
        order[i].primary = eligible[i].y;
        order[i].secondary = eligible[i].x0;
        order[i].tie = i;
        order[i].item = NULL;
    }
    if (sort_entries(order, m) < 0)
        goto done;
    Py_ssize_t ngutters = 0;
    for (Py_ssize_t i = 1; i < m; i++) {
        Span *a = &eligible[order[i - 1].tie], *b = &eligible[order[i].tie];
        double middle = (a->x1 + b->x0) / 2;
        if (fabs(a->y - b->y) <= pair_distance && b->x0 - a->x1 >= 12 &&
            page_width * 0.35 <= middle && middle <= page_width * 0.65)
            work[ngutters++] = middle;
    }
    if (ngutters)
        splits[nsplits++] = median(work, ngutters);
    int have_best = 0;
    double best_split = 0.0, best_score = -INFINITY, best_confidence = 0.0;
    double margin = 6.0 >= page_width * 0.008 ? 6.0 : page_width * 0.008;
    for (int s = 0; s < nsplits; s++) {
        double split = splits[s];
        Py_ssize_t left = 0, right = 0, crossing = 0;
        double left_max_x1 = 0, right_min_x0 = 0;
        for (Py_ssize_t i = 0; i < m; i++) {
            Span *line = &eligible[i];
            if (line->x1 <= split - margin) {
                if (!left || line->x1 > left_max_x1)
                    left_max_x1 = line->x1;
                left++;
            }
            if (line->x0 >= split + margin) {
                if (!right || line->x0 < right_min_x0)
                    right_min_x0 = line->x0;
                right_ys[right++] = line->y;
            }
            if (line->x0 < split - margin && line->x1 > split + margin)
                crossing++;
        }
        Py_ssize_t count = left <= right ? left : right;
        if (count < min_lines)
            continue;
        if (require_alignment) {
            double tolerance = 12.0 >= page_width * 0.02 ? 12.0 : page_width * 0.02;
            int misaligned = 0;
            for (int side = 0; side < 2 && !misaligned; side++) {
                Py_ssize_t members = 0;
                for (Py_ssize_t i = 0; i < m; i++) {
                    Span *line = &eligible[i];
                    if (side == 0 ? line->x1 <= split - margin : line->x0 >= split + margin)
                        work[members++] = line->x0;
                }
                double start = median(work, members); /* the count below ignores order */
                Py_ssize_t near = 0;
                for (Py_ssize_t i = 0; i < members; i++)
                    if (fabs(work[i] - start) <= tolerance)
                        near++;
                if ((double)near / (double)members < 0.75)
                    misaligned = 1;
            }
            if (misaligned)
                continue;
        }
        sort_doubles(right_ys, right, work); /* work is free again here */
        Py_ssize_t paired = 0;
        for (Py_ssize_t i = 0; i < m; i++) {
            Span *line = &eligible[i];
            if (!(line->x1 <= split - margin))
                continue;
            Py_ssize_t position = bisect_left_doubles(right_ys, right, line->y);
            for (Py_ssize_t k = position - 1; k <= position; k++)
                if (k >= 0 && k < right && fabs(line->y - right_ys[k]) <= pair_distance) {
                    paired++;
                    break;
                }
        }
        double ratio = (double)paired / (double)count;
        if (ratio < pair_fraction)
            continue;
        double half = (double)m / 2;
        double coverage = (double)count / (half > 1 ? half : 1.0);
        double crosses = (double)crossing / (double)m;
        double c1 = 1.0 <= coverage ? 1.0 : coverage;
        double c2 = 1.0 <= ratio ? 1.0 : ratio;
        double total = 0.35 * c1 + 0.55 * c2 + 0.10 * (1.0 - crosses);
        double confidence = 1.0 <= total ? 1.0 : total;
        double score = (double)count * 0.8 + (double)paired * 1.3 - (double)crossing * 1.1;
        double gutter_center = (left_max_x1 + right_min_x0) / 2;
        score -= fabs(split - gutter_center) * 0.01;
        if (score > best_score) {
            best_score = score;
            best_split = split;
            best_confidence = confidence;
            have_best = 1;
        }
    }
    if (!have_best || best_confidence < min_confidence)
        result = Py_BuildValue("(Od)", Py_None, best_confidence);
    else
        result = Py_BuildValue("(dd)", best_split, best_confidence);
done:
    PyMem_Free(eligible);
    PyMem_Free(work);
    PyMem_Free(right_ys);
    PyMem_Free(order);
    Py_DECREF(seq);
    return result;
}

/* ----------------------------------------------------- paragraph_blocks */

typedef struct {
    PyObject *line, *text, *groups;
    double x0, y0, x1, y1, y, size;
} LineInfo;

/* re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", text): the pattern cannot gain a match by
 * backtracking, so one greedy scan decides it. */
static int numbered_heading(PyObject *text) {
    Py_ssize_t n = PyUnicode_GET_LENGTH(text), i = 0;
#ifdef Py_LIMITED_API
#define AT(k) PyUnicode_ReadChar(text, (k))
#else
    int kind = PyUnicode_KIND(text);
    const void *data = PyUnicode_DATA(text);
#define AT(k) PyUnicode_READ(kind, data, (k))
#endif
    if (i >= n || !is_decimal(AT(i)))
        return 0;
    while (i < n && is_decimal(AT(i)))
        i++;
    while (i + 1 < n && AT(i) == '.' && is_decimal(AT(i + 1))) {
        i++;
        while (i < n && is_decimal(AT(i)))
            i++;
    }
    if (i < n && AT(i) == '.')
        i++;
    if (i >= n || !is_space(AT(i)))
        return 0;
    while (i < n && is_space(AT(i)))
        i++;
    return i < n && AT(i) >= 'A' && AT(i) <= 'Z';
#undef AT
}

static double line_type_size(LineInfo *info) {
    if (Py_IS_TYPE(info->groups, WordRunsType)) {
        WordRunsObject *runs = (WordRunsObject *)info->groups;
        Py_ssize_t total = Py_SIZE(runs);
        double height = 0.0 >= info->y1 - info->y0 ? 0.0 : info->y1 - info->y0;
        if (!total)
            return 1.0 >= height ? 1.0 : height;
        double *heights = PyMem_Malloc(sizeof(double) * (size_t)total);
        if (!heights) {
            PyErr_NoMemory();
            return -1.0;
        }
        for (Py_ssize_t i = 0; i < total; i++)
            heights[i] = G(runs->glyphs[i])->y1 - G(runs->glyphs[i])->y0;
        double value = median(heights, total);
        PyMem_Free(heights);
        return value;
    }
    PyObject *seq = PySequence_Fast(info->groups, "groups must be a sequence");
    if (!seq)
        return -1.0;
    Py_ssize_t total = 0, ngroups = PySequence_Fast_GET_SIZE(seq);
    for (Py_ssize_t w = 0; w < ngroups; w++) {
        PyObject *group = PySequence_Fast_GET_ITEM(seq, w);
        if (!PySequence_Check(group)) {
            Py_DECREF(seq);
            PyErr_SetString(PyExc_TypeError, "group must be a sequence");
            return -1.0;
        }
        total += PySequence_Size(group);
    }
    double height = 0.0 >= info->y1 - info->y0 ? 0.0 : info->y1 - info->y0;
    if (!total) {
        Py_DECREF(seq);
        return 1.0 >= height ? 1.0 : height;
    }
    double *heights = PyMem_Malloc(sizeof(double) * (size_t)total);
    if (!heights) {
        Py_DECREF(seq);
        PyErr_NoMemory();
        return -1.0;
    }
    Py_ssize_t k = 0;
    for (Py_ssize_t w = 0; w < ngroups; w++) {
        PyObject *group = PySequence_Fast(PySequence_Fast_GET_ITEM(seq, w), "group");
        if (!group) {
            PyMem_Free(heights);
            Py_DECREF(seq);
            return -1.0;
        }
        for (Py_ssize_t i = 0; i < PySequence_Fast_GET_SIZE(group); i++) {
            PyObject *g = PySequence_Fast_GET_ITEM(group, i);
            if (!PyObject_TypeCheck(g, GlyphType)) {
                Py_DECREF(group);
                PyMem_Free(heights);
                Py_DECREF(seq);
                PyErr_SetString(PyExc_TypeError, "expected native glyphs");
                return -1.0;
            }
            heights[k++] = G(g)->y1 - G(g)->y0;
        }
        Py_DECREF(group);
    }
    double value = median(heights, total);
    PyMem_Free(heights);
    Py_DECREF(seq);
    return value;
}

/* _left_to_right: order[0:n] holds the lines sorted by (y, x0) (tie: info index); read
 * each visual row (_row_ends) left to right, stable by x0. run and moved hold n each. */
static int left_to_right(SortEntry *order, const LineInfo *info, Py_ssize_t n, SortEntry *run,
                         Py_ssize_t *moved) {
    for (Py_ssize_t start = 0, end; start < n; start = end) {
        const LineInfo *first = &info[order[start].tie];
        double height = box_height(first->y0, first->y1);
        for (end = start + 1; end < n; end++) {
            const LineInfo *line = &info[order[end].tie];
            if (line->y - first->y > row_limit(height, box_height(line->y0, line->y1)))
                break;
        }
        Py_ssize_t m = end - start;
        if (m < 2)
            continue;
        for (Py_ssize_t j = 0; j < m; j++) {
            run[j].primary = info[order[start + j].tie].x0;
            run[j].secondary = 0.0;
            run[j].tie = j; /* sorted() keeps the (y, x0) order of equal x0 */
            run[j].item = NULL;
        }
        if (sort_entries(run, m) < 0)
            return -1;
        for (Py_ssize_t j = 0; j < m; j++)
            moved[j] = order[start + run[j].tie].tie;
        for (Py_ssize_t j = 0; j < m; j++)
            order[start + j].tie = moved[j];
    }
    return 0;
}

/* paragraph_blocks(lines, paragraph_gap_factor) -> list[Paragraph], as paper_columnfix. */
static PyObject *paragraph_blocks(PyObject *self, PyObject *args) {
    PyObject *lines_obj;
    double factor;
    if (!PyArg_ParseTuple(args, "Od", &lines_obj, &factor))
        return NULL;
    if (!box_type || !paragraph_type) {
        PyErr_SetString(PyExc_RuntimeError, "_native.configure() was not called");
        return NULL;
    }
    PyObject *seq = PySequence_Fast(lines_obj, "lines must be a sequence");
    if (!seq)
        return NULL;
    Py_ssize_t n = PySequence_Fast_GET_SIZE(seq);
    PyObject *result = PyList_New(0);
    LineInfo *info = PyMem_Calloc((size_t)n + 1, sizeof(LineInfo));
    SortEntry *order = PyMem_Malloc(sizeof(SortEntry) * ((size_t)n + 1));
    double *work = PyMem_Malloc(sizeof(double) * ((size_t)n + 1));
    Py_ssize_t *starts = PyMem_Malloc(sizeof(Py_ssize_t) * ((size_t)n + 2));
    SortEntry *run = PyMem_Malloc(sizeof(SortEntry) * ((size_t)n + 1));
    Py_ssize_t *moved = PyMem_Malloc(sizeof(Py_ssize_t) * ((size_t)n + 1));
    if (!result || !info || !order || !work || !starts || !run || !moved) {
        PyErr_NoMemory();
        goto error;
    }
    if (n == 0)
        goto done;
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *line = PySequence_Fast_GET_ITEM(seq, i);
        info[i].line = line;
        info[i].text = PyObject_GetAttr(line, names_line[0]);
        info[i].groups = PyObject_GetAttr(line, names_line[2]);
        if (!info[i].text || !info[i].groups || !PyUnicode_Check(info[i].text))
            goto error;
        if (read_box(line, &info[i].x0, &info[i].y0, &info[i].x1, &info[i].y1) < 0)
            goto error;
        info[i].y = (info[i].y0 + info[i].y1) / 2;
        order[i].primary = info[i].y;
        order[i].secondary = info[i].x0;
        order[i].tie = i;
        order[i].item = NULL;
    }
    /* Top to bottom; lines of one visual row (as lines() keeps them) left to right. */
    if (sort_entries(order, n) < 0 || left_to_right(order, info, n, run, moved) < 0)
        goto error;
    for (Py_ssize_t i = 0; i < n; i++) {
        LineInfo *line = &info[order[i].tie];
        double height = 0.0 >= line->y1 - line->y0 ? 0.0 : line->y1 - line->y0;
        work[i] = 2.0 >= height ? 2.0 : height;
    }
    double gap = median(work, n) * factor;
    double normal_gap = 3.0 >= gap ? 3.0 : gap;
    for (Py_ssize_t i = 0; i < n; i++) {
        info[i].size = line_type_size(&info[i]);
        if (info[i].size < 0 && PyErr_Occurred())
            goto error;
    }
    /* Group consecutive (ordered) lines into paragraphs. */
    Py_ssize_t ngroups = 0;
    starts[ngroups++] = 0;
    for (Py_ssize_t i = 1; i < n; i++) {
        LineInfo *line = &info[order[i].tie], *last = &info[order[i - 1].tie];
        int heading = numbered_heading(line->text);
        double size = line->size, last_size = last->size;
        double smaller = size <= last_size ? size : last_size;
        int resized = PyUnicode_GET_LENGTH(line->text) > 3 && PyUnicode_GET_LENGTH(last->text) > 3 &&
                      fabs(size - last_size) > 0.25 * smaller;
        if (line->y0 - last->y1 > normal_gap || heading || resized)
            starts[ngroups++] = i;
    }
    starts[ngroups] = n;
    for (Py_ssize_t g = 0; g < ngroups; g++) {
        Py_ssize_t first = starts[g], end = starts[g + 1];
        PyObject *parts = PyList_New(0), *members = PyTuple_New(end - first);
        if (!parts || !members) {
            Py_XDECREF(parts);
            Py_XDECREF(members);
            goto error;
        }
        LineInfo *head = &info[order[first].tie];
        double x0 = head->x0, y0 = head->y0, x1 = head->x1, y1 = head->y1;
        Py_INCREF(head->line);
        PyTuple_SET_ITEM(members, 0, head->line);
        /* Last character of the text built so far (text.endswith("-")). */
        Py_ssize_t head_length = PyUnicode_GET_LENGTH(head->text);
        int has_last = head_length > 0;
        Py_UCS4 last_char = has_last ? PyUnicode_READ_CHAR(head->text, head_length - 1) : 0;
        int failed = PyList_Append(parts, head->text) < 0;
        for (Py_ssize_t i = first + 1; i < end && !failed; i++) {
            LineInfo *line = &info[order[i].tie];
            Py_ssize_t length = PyUnicode_GET_LENGTH(line->text);
            int lower = length && is_lower(PyUnicode_READ_CHAR(line->text, 0));
            if (!(has_last && last_char == '-' && lower)) {
                PyObject *space = PyUnicode_FromStringAndSize(" ", 1);
                failed = !space || PyList_Append(parts, space) < 0;
                Py_XDECREF(space);
                has_last = 1;
                last_char = ' ';
            }
            if (!failed)
                failed = PyList_Append(parts, line->text) < 0;
            if (length) {
                has_last = 1;
                last_char = PyUnicode_READ_CHAR(line->text, length - 1);
            }
            if (line->x0 < x0) x0 = line->x0;
            if (line->y0 < y0) y0 = line->y0;
            if (line->x1 > x1) x1 = line->x1;
            if (line->y1 > y1) y1 = line->y1;
            Py_INCREF(line->line);
            PyTuple_SET_ITEM(members, i - first, line->line);
        }
        PyObject *empty = failed ? NULL : PyUnicode_FromStringAndSize("", 0);
        PyObject *text = empty ? PyUnicode_Join(empty, parts) : NULL;
        Py_XDECREF(empty);
        Py_DECREF(parts);
        PyObject *box = text ? make_box(x0, y0, x1, y1) : NULL;
        PyObject *values[3] = {text, box, members};
        PyObject *paragraph = box ? build(paragraph_type, names_paragraph, values, 3) : NULL;
        Py_XDECREF(text);
        Py_XDECREF(box);
        Py_DECREF(members);
        if (!paragraph || PyList_Append(result, paragraph) < 0) {
            Py_XDECREF(paragraph);
            goto error;
        }
        Py_DECREF(paragraph);
    }
done:
    for (Py_ssize_t i = 0; i < n; i++) {
        Py_XDECREF(info[i].text);
        Py_XDECREF(info[i].groups);
    }
    PyMem_Free(info);
    PyMem_Free(order);
    PyMem_Free(work);
    PyMem_Free(starts);
    PyMem_Free(run);
    PyMem_Free(moved);
    Py_DECREF(seq);
    return result;
error:
    Py_CLEAR(result);
    goto done;
}

/* wide_rows(lines, min_chars) -> rows holding 3+ lines among lines of min_chars or more,
 * rows grouped as in _upright_layout (each line within 4 pt of its row's first line). */
static PyObject *wide_rows(PyObject *self, PyObject *args) {
    PyObject *lines_obj;
    Py_ssize_t min_chars;
    if (!PyArg_ParseTuple(args, "OO&", &lines_obj, clipped_size, &min_chars))
        return NULL;
    PyObject *seq = PySequence_Fast(lines_obj, "lines must be a sequence");
    if (!seq)
        return NULL;
    Py_ssize_t n = PySequence_Fast_GET_SIZE(seq), wide = 0, members = 0;
    double row_y = 0;
    for (Py_ssize_t i = 0; i < n; i++) {
        PyObject *line = PySequence_Fast_GET_ITEM(seq, i);
        PyObject *text = PyObject_GetAttr(line, names_line[0]);
        if (!text || !PyUnicode_Check(text)) {
            Py_XDECREF(text);
            Py_DECREF(seq);
            if (!PyErr_Occurred())
                PyErr_SetString(PyExc_TypeError, "line text must be str");
            return NULL;
        }
        Py_ssize_t length = PyUnicode_GET_LENGTH(text);
        Py_DECREF(text);
        if (length < min_chars)
            continue;
        double x0, y0, x1, y1;
        if (read_box(line, &x0, &y0, &x1, &y1) < 0) {
            Py_DECREF(seq);
            return NULL;
        }
        double y = (y0 + y1) / 2;
        if (members && fabs(row_y - y) <= 4) {
            members++;
        } else {
            wide += members >= 3;
            row_y = y;
            members = 1;
        }
    }
    wide += members >= 3;
    Py_DECREF(seq);
    return PyLong_FromSsize_t(wide);
}

/* type_size(groups, height) -> median glyph height, else max(1.0, height); as _type_size. */
static PyObject *type_size(PyObject *self, PyObject *args) {
    LineInfo info = {0};
    double height;
    if (!PyArg_ParseTuple(args, "Od", &info.groups, &height))
        return NULL;
    info.y1 = height; /* line_type_size falls back to max(1.0, y1 - y0) */
    double value = line_type_size(&info);
    if (value < 0 && PyErr_Occurred())
        return NULL;
    return PyFloat_FromDouble(value);
}

/* configure(Box, Paragraph): classes the native code builds. */
static PyObject *configure(PyObject *self, PyObject *args) {
    PyObject *box, *paragraph;
    if (!PyArg_ParseTuple(args, "OO", &box, &paragraph))
        return NULL;
    Py_INCREF(box);
    Py_INCREF(paragraph);
    Py_XSETREF(box_type, box);
    Py_XSETREF(paragraph_type, paragraph);
    Py_RETURN_NONE;
}

/* ---------------------------------------------------------- path rules */

typedef struct {
    float a, b, c, d, e, f;
} RawMatrix; /* FS_MATRIX */

typedef int (*count_fn)(void *);
typedef void *(*object_at_fn)(void *, int);
typedef void *(*form_object_at_fn)(void *, unsigned long);
typedef int (*object_type_fn)(void *);
typedef int (*matrix_fn)(void *, RawMatrix *);
typedef int (*draw_mode_fn)(void *, int *, int *);
typedef int (*point_fn)(void *, float *, float *);

typedef struct {
    count_fn count_objects;
    object_at_fn get_object;
    object_type_fn object_type;
    count_fn form_count;
    form_object_at_fn form_object;
    matrix_fn get_matrix;
    count_fn count_segments;
    draw_mode_fn draw_mode;
    object_at_fn get_segment;
    point_fn get_point;
    object_type_fn segment_type;
    object_type_fn segment_close;
    int path_type, form_type, lineto, moveto;
    int max_path_segments;
    long long budget;
    long long object_budget;
    double aligned;
    PyObject *horizontal, *vertical;
} PathScan;

typedef struct {
    double a, b, c, d, e, f;
} Affine;

/* paper_columnfix.multiply: apply first, then second. */
static Affine affine_multiply(Affine m1, Affine m2) {
    Affine r = {m1.a * m2.a + m1.b * m2.c, m1.a * m2.b + m1.b * m2.d,
                m1.c * m2.a + m1.d * m2.c, m1.c * m2.b + m1.d * m2.d,
                m1.e * m2.a + m1.f * m2.c + m2.e, m1.e * m2.b + m1.f * m2.d + m2.f};
    return r;
}

static int append_edge(PyObject *list, double position, double start, double end) {
    PyObject *edge = Py_BuildValue("(ddd)", position, start, end);
    if (!edge)
        return -1;
    int status = PyList_Append(list, edge);
    Py_DECREF(edge);
    return status;
}

/* tables._add_rule */
static int add_rule(PathScan *scan, double x0, double y0, double x1, double y1) {
    if (fabs(y0 - y1) <= scan->aligned && scan->aligned < fabs(x1 - x0))
        return append_edge(scan->horizontal, (y0 + y1) / 2, x1 < x0 ? x1 : x0, x1 > x0 ? x1 : x0);
    if (fabs(x0 - x1) <= scan->aligned && scan->aligned < fabs(y1 - y0))
        return append_edge(scan->vertical, (x0 + x1) / 2, y1 < y0 ? y1 : y0, y1 > y0 ? y1 : y0);
    return 0;
}

/* tables._matrix */
static int object_matrix(PathScan *scan, void *handle, Affine *out) {
    RawMatrix raw = {0};
    if (!scan->get_matrix(handle, &raw))
        return 0;
    Affine m = {raw.a, raw.b, raw.c, raw.d, raw.e, raw.f};
    *out = m;
    return 1;
}

/* tables._segments */
static int path_segments(PathScan *scan, void *handle, int count, Affine m) {
    int have_start = 0, have_previous = 0;
    double start_x = 0, start_y = 0, previous_x = 0, previous_y = 0;
    for (int index = 0; index < count; index++) {
        void *segment = scan->get_segment(handle, index);
        float x = 0, y = 0;
        if (!segment || !scan->get_point(segment, &x, &y)) {
            have_start = have_previous = 0;
            continue;
        }
        double px = x, py = y;
        double point_x = m.a * px + m.c * py + m.e, point_y = m.b * px + m.d * py + m.f;
        int kind = scan->segment_type(segment);
        if (kind == scan->moveto) {
            start_x = point_x, start_y = point_y, have_start = 1;
        } else if (kind == scan->lineto && have_previous) {
            if (add_rule(scan, previous_x, previous_y, point_x, point_y) < 0)
                return -1;
        }
        previous_x = point_x, previous_y = point_y, have_previous = 1;
        if (scan->segment_close(segment) && have_start) {
            if (add_rule(scan, point_x, point_y, start_x, start_y) < 0)
                return -1;
            previous_x = start_x, previous_y = start_y;
        }
    }
    return 0;
}

/* One path object of tables._python_ruling_edges: 0 done, 1 over budget, -1 error. */
static int path_rules_of(PathScan *scan, void *handle, Affine parent) {
    int count = scan->count_segments(handle);
    if (count < 2 || count > scan->max_path_segments)
        return 0;
    int fill = 0, stroke = 0;
    if (scan->draw_mode(handle, &fill, &stroke) && !fill && !stroke)
        return 0; /* Neither filled nor stroked: invisible. */
    Affine own;
    if (!object_matrix(scan, handle, &own))
        return 0;
    scan->budget -= count;
    if (scan->budget < 0)
        return 1;
    Affine m = affine_multiply(own, parent);
    if (count == 2) {
        void *first = scan->get_segment(handle, 0), *second = scan->get_segment(handle, 1);
        float x = 0, y = 0;
        if (first && second && scan->get_point(first, &x, &y)) {
            double px = x, py = y;
            if (scan->get_point(second, &x, &y) && scan->segment_type(second) == scan->lineto) {
                double qx = x, qy = y;
                return add_rule(scan, m.a * px + m.c * py + m.e, m.b * px + m.d * py + m.f,
                                m.a * qx + m.c * qy + m.e, m.b * qx + m.d * qy + m.f);
            }
        }
        return 0;
    }
    return path_segments(scan, handle, count, m);
}

/* tables._path_objects, walking Form XObjects up to depth 15. */
static int walk_objects(PathScan *scan, void *container, int is_form, Affine parent, int depth) {
    int total = is_form ? scan->form_count(container) : scan->count_objects(container);
    if (total < 0 || (long long)total > scan->object_budget)
        return 1;
    scan->object_budget -= total; /* Reserve before fetching any children. */
    for (int k = 0; k < total; k++) {
        void *handle = is_form ? scan->form_object(container, (unsigned long)k)
                               : scan->get_object(container, k);
        if (!handle)
            continue;
        int kind = scan->object_type(handle);
        int status = 0;
        if (kind == scan->path_type) {
            status = path_rules_of(scan, handle, parent);
        } else if (kind == scan->form_type) {
            if (depth >= 15)
                return 1;
            Affine own;
            if (object_matrix(scan, handle, &own))
                status = walk_objects(scan, handle, 1, affine_multiply(own, parent), depth + 1);
        }
        if (status)
            return status;
    }
    return 0;
}

/* path_rules(page, visible, functions, kinds, max_path_segments, page_budget, aligned,
 *            object_budget=100000)
 *   -> (horizontal, vertical, over_budget)
 * As tables._python_ruling_edges. ``functions`` are the addresses of tables.PATH_FUNCTIONS,
 * ``kinds`` the PDFium constants (path object, form object, line-to, move-to). */
static PyObject *path_rules(PyObject *self, PyObject *args) {
    PyObject *page_obj, *functions;
    Affine visible;
    PathScan scan = {0};
    scan.object_budget = 100000;
    if (!PyArg_ParseTuple(args, "O(dddddd)O(iiii)iLd|L", &page_obj, &visible.a, &visible.b,
                          &visible.c, &visible.d, &visible.e, &visible.f, &functions,
                          &scan.path_type, &scan.form_type, &scan.lineto, &scan.moveto,
                          &scan.max_path_segments, &scan.budget, &scan.aligned,
                          &scan.object_budget))
        return NULL;
    void *slots[12];
    if (!PyTuple_Check(functions) || PyTuple_GET_SIZE(functions) != 12) {
        PyErr_SetString(PyExc_TypeError, "path_rules needs 12 function addresses");
        return NULL;
    }
    for (int i = 0; i < 12; i++)
        slots[i] = PyLong_AsVoidPtr(PyTuple_GET_ITEM(functions, i));
    void *page = PyLong_AsVoidPtr(page_obj);
    if (PyErr_Occurred())
        return NULL;
    scan.count_objects = (count_fn)slots[0];
    scan.get_object = (object_at_fn)slots[1];
    scan.object_type = (object_type_fn)slots[2];
    scan.form_count = (count_fn)slots[3];
    scan.form_object = (form_object_at_fn)slots[4];
    scan.get_matrix = (matrix_fn)slots[5];
    scan.count_segments = (count_fn)slots[6];
    scan.draw_mode = (draw_mode_fn)slots[7];
    scan.get_segment = (object_at_fn)slots[8];
    scan.get_point = (point_fn)slots[9];
    scan.segment_type = (object_type_fn)slots[10];
    scan.segment_close = (object_type_fn)slots[11];
    scan.horizontal = PyList_New(0);
    scan.vertical = PyList_New(0);
    if (!scan.horizontal || !scan.vertical)
        goto error;
    int status = walk_objects(&scan, page, 0, visible, 0);
    if (status < 0)
        goto error;
    if (status > 0) {
        Py_SETREF(scan.horizontal, PyList_New(0));
        Py_SETREF(scan.vertical, PyList_New(0));
        if (!scan.horizontal || !scan.vertical)
            goto error;
    }
    return Py_BuildValue("(NNO)", scan.horizontal, scan.vertical, status > 0 ? Py_True : Py_False);
error:
    Py_XDECREF(scan.horizontal);
    Py_XDECREF(scan.vertical);
    return NULL;
}

/* -------------------------------------------------------------- module */

static PyMethodDef methods[] = {
    {"characters", characters, METH_VARARGS, "As paper_columnfix._characters on an open text page."},
    {"reads_left_to_right", reads_left_to_right, METH_O, "As paper_columnfix._reads_left_to_right."},
    {"text_rows", text_rows, METH_O, "As paper_columnfix._text_rows."},
    {"word_groups", word_groups, METH_VARARGS, "As paper_columnfix._word_groups."},
    {"lines", lines, METH_VARARGS, "Core of paper_columnfix._get_lines."},
    {"column_split", column_split, METH_VARARGS, "As paper_columnfix._column_split."},
    {"type_size", type_size, METH_VARARGS, "As paper_columnfix._type_size."},
    {"paragraph_blocks", paragraph_blocks, METH_VARARGS, "As paper_columnfix.paragraph_blocks."},
    {"configure", configure, METH_VARARGS, "Register the Box and Paragraph classes."},
    {"split_upright", split_upright, METH_O, "Upright and turned glyphs, in order."},
    {"wide_rows", wide_rows, METH_VARARGS, "Rows of 3+ long lines, as _upright_layout counts them."},
    {"path_rules", path_rules, METH_VARARGS, "As tables._python_ruling_edges on a loaded page."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "_native",
                                     "Optional native core of sailing_pdf's text layout.", -1,
                                     methods};

PyMODINIT_FUNC PyInit__native(void) {
    object_new = (newfunc)PyType_GetSlot(&PyBaseObject_Type, Py_tp_new);
    if (!object_new)
        return NULL;
    if (!(GlyphType = (PyTypeObject *)PyType_FromSpec(&glyph_spec)) ||
        !(WordRunsType = (PyTypeObject *)PyType_FromSpec(&word_runs_spec)))
        return NULL;
#ifdef Py_LIMITED_API
    const char *methods[4] = {"isspace", "isprintable", "isdecimal", "islower"};
    for (int i = 0; i < 4; i++)
        if (!(class_methods[i] = PyUnicode_InternFromString(methods[i])))
            return NULL;
#endif
    const char *box_fields[4] = {"x0", "y0", "x1", "y1"};
    const char *line_fields[3] = {"text", "bbox", "_groups"};
    const char *paragraph_fields[3] = {"text", "bbox", "lines"};
    for (int i = 0; i < 4; i++)
        if (!(names_box[i] = PyUnicode_InternFromString(box_fields[i])))
            return NULL;
    for (int i = 0; i < 3; i++)
        if (!(names_line[i] = PyUnicode_InternFromString(line_fields[i])) ||
            !(names_paragraph[i] = PyUnicode_InternFromString(paragraph_fields[i])))
            return NULL;
    PyObject *m = PyModule_Create(&module);
    if (!m)
        return NULL;
    Py_INCREF(GlyphType);
    if (PyModule_AddObject(m, "Glyph", (PyObject *)GlyphType) < 0) {
        Py_DECREF(GlyphType);
        Py_DECREF(m);
        return NULL;
    }
    Py_INCREF(WordRunsType);
    if (PyModule_AddObject(m, "WordRuns", (PyObject *)WordRunsType) < 0) {
        Py_DECREF(WordRunsType);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
