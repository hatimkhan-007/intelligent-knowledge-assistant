import { createContext, useContext, useEffect, useMemo, useState } from "react";
import {
  browserLocalPersistence,
  browserSessionPersistence,
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  sendEmailVerification,
  sendPasswordResetEmail,
  setPersistence,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
} from "firebase/auth";
import { auth, googleProvider } from "../lib/firebase";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(auth));
  const [, bump] = useState(0); // re-render after profile updates (Firebase mutates the user object)

  useEffect(() => {
    if (!auth) return undefined;
    return onAuthStateChanged(auth, (u) => {
      setUser(u);
      setLoading(false);
    });
  }, []);

  const value = useMemo(
    () => ({
      user,
      loading,
      async login(email, password, remember = true) {
        await setPersistence(auth, remember ? browserLocalPersistence : browserSessionPersistence);
        return signInWithEmailAndPassword(auth, email.trim(), password);
      },
      async register({ name, email, password }) {
        try {
          const cred = await createUserWithEmailAndPassword(
            auth,
            email.trim(),
            password
          );

          if (name.trim()) {
            await updateProfile(cred.user, {
              displayName: name.trim(),
            });
          }

          await sendEmailVerification(cred.user).catch((error) => {
            console.warn("Verification email failed:", error.code, error.message);
          });

          setUser(cred.user);
          bump((n) => n + 1);

          return cred;
        } catch (error) {
          console.error("Firebase registration failed:", error.code, error.message);
          throw error;
        }
      },
      loginWithGoogle: () => signInWithPopup(auth, googleProvider),
      resetPassword: (email) => sendPasswordResetEmail(auth, email.trim()),
      resendVerification: () => sendEmailVerification(auth.currentUser),
      async updateName(name) {
        await updateProfile(auth.currentUser, { displayName: name.trim() });
        bump((n) => n + 1);
      },
      async refreshUser() {
        await auth.currentUser?.reload();
        bump((n) => n + 1);
      },
      logout: () => signOut(auth),
    }),
    [user, loading],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
