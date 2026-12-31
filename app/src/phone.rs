//! What a window on Android cannot do by itself (choose files, the keyboard, Downloads) is done by android/java/.../Main.java: one call each way.
#[cfg(target_os = "android")]
mod bridge {
    use eframe::egui;
    use jni::objects::{GlobalRef, JClass, JString};
    use jni::{errors::Result, JNIEnv, JavaVM};
    use std::sync::{Mutex, OnceLock};

    static JAVA: OnceLock<(JavaVM, GlobalRef)> = OnceLock::new();
    static TOLD: Mutex<Vec<(String, String)>> = Mutex::new(vec![]);
    pub static WINDOW: OnceLock<egui::Context> = OnceLock::new();

    fn words(env: &mut JNIEnv, s: &JString) -> Result<String> {
        Ok(env.get_string(s)?.into())
    }

    /// Java tells something: kept until the window asks for it
    #[no_mangle]
    pub extern "system" fn Java_com_furahan_fura3dxplus_cars_Main_tell(mut env: JNIEnv, class: JClass, what: JString, text: JString) {
        if JAVA.get().is_none() {
            if let (Ok(vm), Ok(class)) = (env.get_java_vm(), env.new_global_ref(&class)) {
                let _ = JAVA.set((vm, class));
            }
        }
        if let (Ok(what), Ok(text)) = (words(&mut env, &what), words(&mut env, &text)) {
            TOLD.lock().unwrap().push((what, text));
            if let Some(c) = WINDOW.get() {
                c.request_repaint();
            }
        }
    }

    pub fn call(what: &str, a: &str, b: &str) -> String {
        let Some((vm, class)) = JAVA.get() else { return String::new() };
        let ask = || -> Result<String> {
            let mut env = vm.attach_current_thread_permanently()?;
            env.with_local_frame(8, |env| {
                let (what, a, b) = (env.new_string(what)?, env.new_string(a)?, env.new_string(b)?);
                let said = env.call_static_method(<&JClass>::from(class.as_obj()), "call", "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", &[(&what).into(), (&a).into(), (&b).into()])?.l()?;
                words(env, &said.into())
            })
        };
        ask().unwrap_or_else(|e| e.to_string())
    }

    pub fn told(what: &str) -> Option<String> {
        let mut t = TOLD.lock().unwrap();
        let i = t.iter().position(|x| x.0 == what)?;
        Some(t.remove(i).1)
    }
}
#[cfg(target_os = "android")]
pub use bridge::*;

/// Java does `what`; its answer
#[cfg(not(target_os = "android"))]
pub fn call(_what: &str, _a: &str, _b: &str) -> String {
    String::new()
}
/// the next thing Java told under this name
#[cfg(not(target_os = "android"))]
pub fn told(_what: &str) -> Option<String> {
    None
}
pub const PHONE: bool = cfg!(target_os = "android");
