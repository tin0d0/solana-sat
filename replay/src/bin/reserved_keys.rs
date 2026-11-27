//! Prints Agave's reserved account keys (accounts the runtime always treats
//! as read-only), one per line, for scripts/record_full.py.
fn main() {
    for key in agave_reserved_account_keys::ReservedAccountKeys::all_keys_iter() {
        println!("{key}");
    }
}
