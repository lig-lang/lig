use super::*;
use std::{
    cell::{Ref, RefCell, RefMut},
    mem,
    ops::Deref,
};

// A vector or instance lives until its last reference is dropped. References
// compare by identity, as LIG pointers do.
pub(super) struct Handle<T>(Rc<T>);

impl<T> Handle<T> {
    fn new(body: T) -> Self { Self(Rc::new(body)) }

    pub(super) fn address(&self) -> usize { Rc::as_ptr(&self.0) as usize }
}

impl<T> Clone for Handle<T> {
    fn clone(&self) -> Self { Self(self.0.clone()) }
}

impl<T> PartialEq for Handle<T> {
    fn eq(&self, other: &Self) -> bool { Rc::ptr_eq(&self.0, &other.0) }
}

impl<T> Deref for Handle<T> {
    type Target = T;

    fn deref(&self) -> &T { &self.0 }
}

pub(super) struct Vector(RefCell<Entries>);

impl Vector {
    pub(super) fn create(entries: Entries) -> Handle<Self> { Handle::new(Self(RefCell::new(entries))) }

    pub(super) fn entries(&self) -> Ref<'_, Entries> { self.0.borrow() }

    pub(super) fn entries_mut(&self) -> RefMut<'_, Entries> { self.0.borrow_mut() }
}

pub(super) type Fields = HashMap<String, (ClassId, syntax::Field, Option<Value>)>;

pub(super) struct Instance {
    pub(super) class: ClassId,
    fields: RefCell<Fields>,
}

impl Instance {
    pub(super) fn create(class: ClassId, fields: Fields) -> Handle<Self> {
        Handle::new(Self { class, fields: RefCell::new(fields) })
    }

    pub(super) fn fields(&self) -> Ref<'_, Fields> { self.fields.borrow() }

    pub(super) fn set_field(&self, name: &str, value: Value) {
        if let Some((_, _, content)) = self.fields.borrow_mut().get_mut(name) { *content = Some(value); }
    }
}

impl Drop for Vector {
    fn drop(&mut self) {
        release(mem::take(self.0.get_mut()).into_iter().map(|(_, value)| value));
    }
}

impl Drop for Instance {
    fn drop(&mut self) {
        release(mem::take(self.fields.get_mut()).into_values().filter_map(|(_, _, value)| value));
    }
}

// Dropping a long chain of references recursively would exhaust the stack.
// Empty each body before it is dropped and keep the remaining work in a list.
fn release(values: impl Iterator<Item = Value>) {
    let refers = |value: &Value| !matches!(value,
        Value::Int(_) | Value::Real(_) | Value::Str(_) | Value::Bool(_) | Value::Void);
    let mut pending: Vec<_> = values.filter(refers).collect();
    while let Some(value) = pending.pop() {
        match value {
            Value::Vec(vector) | Value::RawVec(vector) => {
                if let Some(mut body) = Rc::into_inner(vector.0) {
                    pending.extend(mem::take(body.0.get_mut()).into_iter().map(|(_, value)| value).filter(refers));
                }
            }
            Value::Obj(instance) | Value::RawObj(instance)
            | Value::Call(Callable::Method(instance, ..) | Callable::Parent(instance, ..) | Callable::Constructor(instance, _)) => {
                if let Some(mut body) = Rc::into_inner(instance.0) {
                    pending.extend(mem::take(body.fields.get_mut()).into_values()
                        .filter_map(|(_, _, value)| value).filter(refers));
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn replaced_vectors_are_released() {
        let inner = Vector::create(Vec::new());
        let outer = Vector::create(vec![(None, Value::Vec(inner.clone()))]);
        assert_eq!(Rc::strong_count(&inner.0), 2);
        outer.entries_mut()[0].1 = Value::Int(1);
        assert_eq!(Rc::strong_count(&inner.0), 1);
        outer.entries_mut()[0].1 = Value::Vec(inner.clone());
        drop(outer);
        assert_eq!(Rc::strong_count(&inner.0), 1);
    }

    #[test]
    fn long_reference_chains_are_released_without_recursion() {
        let mut chain = Vector::create(Vec::new());
        for _ in 0..1_000_000 { chain = Vector::create(vec![(None, Value::Vec(chain))]); }
        drop(chain);
    }
}
