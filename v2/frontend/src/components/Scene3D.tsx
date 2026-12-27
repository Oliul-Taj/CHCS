import React, { useEffect, useRef } from "react";
import * as THREE from "three";

interface Scene3DProps {
  className?: string;
}

/**
 * Interactive Three.js 3D Spatial Medical Network:
 * - Rotating glowing DNA double-helix backbone
 * - Orbital multi-facility telemetry nodes connected by subtle data arcs
 * - Mouse parallax depth response
 */
export const Scene3D: React.FC<Scene3DProps> = ({ className = "" }) => {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const width = container.clientWidth || window.innerWidth;
    const height = container.clientHeight || window.innerHeight;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(48, width / height, 0.1, 100);
    camera.position.set(0, 0.5, 9.5);

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      return; // Graceful fallback if WebGL unavailable
    }

    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.appendChild(renderer.domElement);

    const group = new THREE.Group();
    scene.add(group);

    // 1. DNA Double Helix
    const helixGroup = new THREE.Group();
    const pairs = 28;
    const radius = 1.45;
    const heightSpan = 7.4;

    const matA = new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.9 });
    const matB = new THREE.MeshBasicMaterial({ color: 0x10b981, transparent: true, opacity: 0.9 });
    const sphereGeo = new THREE.SphereGeometry(0.085, 12, 12);
    const rungMat = new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.28 });

    const lineGeos: THREE.BufferGeometry[] = [];
    for (let i = 0; i < pairs; i++) {
      const t = i / (pairs - 1);
      const angle = t * Math.PI * 3.8;
      const y = (t - 0.5) * heightSpan;

      const x1 = Math.cos(angle) * radius;
      const z1 = Math.sin(angle) * radius;
      const x2 = Math.cos(angle + Math.PI) * radius;
      const z2 = Math.sin(angle + Math.PI) * radius;

      const nodeA = new THREE.Mesh(sphereGeo, matA);
      nodeA.position.set(x1, y, z1);
      helixGroup.add(nodeA);

      const nodeB = new THREE.Mesh(sphereGeo, matB);
      nodeB.position.set(x2, y, z2);
      helixGroup.add(nodeB);

      const lineGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(x1, y, z1),
        new THREE.Vector3(x2, y, z2),
      ]);
      lineGeos.push(lineGeo);
      helixGroup.add(new THREE.Line(lineGeo, rungMat));
    }

    helixGroup.rotation.z = 0.28;
    helixGroup.position.x = 2.1;
    group.add(helixGroup);

    // 2. Orbital telemetry rings (5 portals)
    const ringGeo = new THREE.TorusGeometry(2.65, 0.012, 8, 96);
    const ringMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.22 });
    const ring1 = new THREE.Mesh(ringGeo, ringMat);
    ring1.rotation.x = Math.PI * 0.42;
    ring1.position.x = 2.1;
    group.add(ring1);

    const ring2Geo = new THREE.TorusGeometry(3.35, 0.01, 8, 96);
    const ring2Mat = new THREE.MeshBasicMaterial({ color: 0x10b981, transparent: true, opacity: 0.16 });
    const ring2 = new THREE.Mesh(ring2Geo, ring2Mat);
    ring2.rotation.x = -Math.PI * 0.32;
    ring2.rotation.y = Math.PI * 0.15;
    ring2.position.x = 2.1;
    group.add(ring2);

    // 3. Ambient Particle Network
    const particleCount = 160;
    const positions = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 18;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 11;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 9 - 2;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const pMat = new THREE.PointsMaterial({ color: 0x7dd3fc, size: 0.045, transparent: true, opacity: 0.55 });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);

    let mouseX = 0;
    let mouseY = 0;
    const onMouseMove = (e: MouseEvent) => {
      mouseX = (e.clientX / window.innerWidth - 0.5) * 2;
      mouseY = (e.clientY / window.innerHeight - 0.5) * 2;
    };
    window.addEventListener("mousemove", onMouseMove);

    const onResize = () => {
      if (!container || !renderer) return;
      const w = container.clientWidth || window.innerWidth;
      const h = container.clientHeight || window.innerHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener("resize", onResize);

    const ro = new ResizeObserver(onResize);
    ro.observe(container);
    const onContextLost = (e: Event) => {
      e.preventDefault();
      cancelAnimationFrame(rafId);
    };
    renderer.domElement.addEventListener("webglcontextlost", onContextLost);

    let rafId = 0;
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      helixGroup.rotation.y += 0.0045;
      ring1.rotation.z += 0.0018;
      ring2.rotation.z -= 0.0014;
      particles.rotation.y += 0.0006;

      group.rotation.y += (mouseX * 0.22 - group.rotation.y) * 0.04;
      group.rotation.x += (-mouseY * 0.12 - group.rotation.x) * 0.04;

      renderer?.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("resize", onResize);
      renderer?.domElement.removeEventListener("webglcontextlost", onContextLost);
      sphereGeo.dispose();
      matA.dispose();
      matB.dispose();
      rungMat.dispose();
      lineGeos.forEach((g) => g.dispose());
      ringGeo.dispose();
      ringMat.dispose();
      ring2Geo.dispose();
      ring2Mat.dispose();
      pGeo.dispose();
      pMat.dispose();
      if (renderer) {
        renderer.dispose();
        if (renderer.domElement.parentNode === container) {
          container.removeChild(renderer.domElement);
        }
      }
    };
  }, []);

  return <div ref={containerRef} className={`pointer-events-none ${className}`} aria-hidden="true" />;
};
