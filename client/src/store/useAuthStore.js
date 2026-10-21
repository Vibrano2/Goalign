import { create } from 'zustand';
import { 
  onAuthStateChanged, 
  signInWithEmailAndPassword, 
  createUserWithEmailAndPassword, 
  signOut as firebaseSignOut 
} from 'firebase/auth';
import { auth } from '../firebase.js';
import { API_BASE_URL } from '../utils/api.js';

const useAuthStore = create((set, get) => ({
  user: null,
  profile: null,
  loading: true,
  profileLoading: false,
  login: (email, password) => {
    return signInWithEmailAndPassword(auth, email, password);
  },
  register: (email, password) => {
    return createUserWithEmailAndPassword(auth, email, password);
  },
  logout: () => {
    set({ user: null, profile: null });
    return firebaseSignOut(auth);
  },
  setProfile: (profile) => set({ profile }),
  fetchProfile: async (currentUser) => {
    const u = currentUser || get().user;
    if (!u) {
      set({ profile: null, profileLoading: false });
      return null;
    }
    set({ profileLoading: true });
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          firebase_uid: u.uid,
          email: u.email,
          display_name: u.displayName || u.email?.split('@')[0] || 'Trader'
        })
      });
      if (res.ok) {
        const data = await res.json();
        const profile = data.user || null;
        set({ profile, profileLoading: false });
        return profile;
      }
    } catch (err) {
      console.warn('Background auth sync warning:', err);
    } finally {
      set({ profileLoading: false });
    }
    return null;
  }
}));

// Setup listener outside React and ensure backend user record exists
onAuthStateChanged(auth, async (currentUser) => {
  useAuthStore.setState({ user: currentUser, loading: false });
  if (currentUser) {
    await useAuthStore.getState().fetchProfile(currentUser);
  } else {
    useAuthStore.setState({ profile: null, profileLoading: false });
  }
});

export default useAuthStore;
