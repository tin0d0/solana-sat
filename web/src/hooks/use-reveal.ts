import {
    createContext,
    useContext,
    useEffect,
    useLayoutEffect,
    useRef,
    useState,
} from 'react';

// Entrance motion: each block fades up once when it scrolls into view.
// Blocks already on screen at load cascade in document order, 40 ms
// apart, so the first viewport assembles itself top to bottom.

const STAGGER_MS = 40;
const STAGGER_LIMIT = 14;

export const RevealContext = createContext(true);

// True once the nearest reveal block is on screen; bars and counters use
// it to start their own animation from zero.
export const useRevealed = () => useContext(RevealContext);

export const useReveal = <T extends HTMLElement>() => {
    const ref = useRef<T>(null);
    const [shown, setShown] = useState(false);
    const [delay, setDelay] = useState(0);

    useLayoutEffect(() => {
        const element = ref.current;
        if (!element) return;
        if (element.getBoundingClientRect().top >= window.innerHeight) return;
        const blocks = Array.from(document.querySelectorAll('[data-reveal]'));
        setDelay(Math.min(blocks.indexOf(element), STAGGER_LIMIT) * STAGGER_MS);
    }, []);

    useEffect(() => {
        const element = ref.current;
        if (!element) return;
        const observer = new IntersectionObserver(
            ([entry]) => {
                if (!entry?.isIntersecting) return;
                setShown(true);
                observer.disconnect();
            },
            { threshold: 0.12 },
        );
        observer.observe(element);
        return () => observer.disconnect();
    }, []);

    return { ref, shown, delay };
};
