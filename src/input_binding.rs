//! Bind a physical input to an action on the lighting state.

use esp32_s3_led_couch::control::LightingState;

/// A physical input that yields a change (diff) since the previous poll.
pub(crate) trait PhysicalInput {
    type Change;

    /// Return `Some(change)` when the input changed since the last call, or
    /// `None` when it did not.
    fn take_change(&mut self) -> Option<Self::Change>;
}

/// A pollable input binding that can apply changes to the lighting state.
pub(crate) trait InputAction {
    /// Poll the input; if it changed, apply the change and report whether the
    /// state changed.
    fn apply(&mut self, state: &mut LightingState, now_ms: u32) -> bool;
}

/// Action invoked when the bound input reports a change. Storing a function
/// pointer keeps bindings with the same input type the same concrete type, so
/// they fit in a plain fixed-size array without trait objects.
type Action<C> = fn(&mut LightingState, u32, C) -> bool;

/// Binds a physical input to an action: poll the input, skip when it did not
/// change, otherwise apply the change to the lighting state.
pub(crate) struct InputBinding<I: PhysicalInput> {
    input: I,
    action: Action<I::Change>,
}

impl<I: PhysicalInput> InputBinding<I> {
    pub(crate) const fn new(input: I, action: Action<I::Change>) -> Self {
        Self { input, action }
    }
}

impl<I: PhysicalInput> InputAction for InputBinding<I> {
    fn apply(&mut self, state: &mut LightingState, now_ms: u32) -> bool {
        match self.input.take_change() {
            Some(change) => (self.action)(state, now_ms, change),
            None => false,
        }
    }
}

/// Poll every binding and report whether any of them changed the state.
pub(crate) fn apply_all<B: InputAction>(
    bindings: &mut [B],
    state: &mut LightingState,
    now_ms: u32,
) -> bool {
    let mut changed = false;
    for binding in bindings {
        changed |= binding.apply(state, now_ms);
    }
    changed
}
