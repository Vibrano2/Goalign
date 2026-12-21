import { create } from 'zustand';
import { 
  onAuthStateChanged, 
  signInWithEmailAndPassword, 
  createUserWithEmailAndPassword, 
  signOut as firebaseSignOut 
} from 'firebase/auth';
import { auth } from '../firebase.js';
import { API_BASE_URL } from '../utils/api.js';

const useAuthStore = create((set) => ({
  user: null,
  loading: true,
  login: (email, password) => {
    return signInWithEmailAndPassword(auth, email, password);
  },
  register: (email, password) => {
    return createUserWithEmailAndPassword(auth, email, password);
  },
  logout: () => {
    return firebaseSignOut(auth);
  }
}));

// Setup listener outside React and ensure backend user record exists
onAuthStateChanged(auth, async (currentUser) => {
  useAuthStore.setState({ user: currentUser, loading: false });
  if (currentUser) {
    try {
      // Identity comes from the verified ID token (attached by the
      // fetch interceptor in main.jsx); the backend ignores any
      // client-supplied UID/email. Only a display name is sent.
      await fetch(`${API_BASE_URL}/api/auth/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          display_name: currentUser.displayName || currentUser.email?.split('@')[0] || 'Trader'
        })
      });
    } catch (err) {
      console.warn('Background auth sync warning:', err);
    }
  }
});

export default useAuthStore;
