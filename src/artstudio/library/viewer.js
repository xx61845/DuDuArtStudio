import {
    Box3, Vector3, Scene, OrthographicCamera, WebGLRenderer, LoadingManager, Texture,
    SRGBColorSpace, MeshStandardMaterial, DirectionalLight, PMREMGenerator, AgXToneMapping,
    FBXLoader, OrbitControls, RoomEnvironment,
} from './viewer.vendor.js';

export async function mountViewer(container, fileURL) {
    async function read(name) {
        const response = await fetch(fileURL('asset/' + name), {mode:'same-origin', redirect:'error'});
        if (!response.ok) throw new Error(name + ' 파일을 열 수 없어요.');
        return name.endsWith('.fbx') ? response.arrayBuffer() : response.blob();
    }
    const [fbx, ...maps] = await Promise.all(['asset.fbx','basecolor.png','normal.png','orm.png'].map(read));
    // Only the studio's four verified files belong in this preview.
    const manager = new LoadingManager().setURLModifier(() => {
        throw new Error('외부 참조가 있는 FBX는 지원하지 않아요.');
    });
    const model = new FBXLoader(manager).parse(fbx, '');
    const mesh = model.children[0];
    if (model.children.length !== 1 || !mesh?.isMesh || !mesh.geometry.attributes.uv) {
        throw new Error('스튜디오에서 가공한 정적 모델이 필요해요.');
    }
    const textures = [];
    let renderer, controls, observer, reflections;
    function dispose() {
        observer?.disconnect();
        controls?.dispose();
        mesh.geometry.dispose();
        for (const m of [mesh.material].flat()) m.dispose();
        for (const texture of textures) {
            texture.dispose();
            texture.image.close();
        }
        reflections?.dispose();
        if (renderer) {
            renderer.domElement.remove();
            renderer.dispose();
            renderer.forceContextLoss();
            renderer = null;
        }
    }
    try {
        for (const png of maps) {
            const pixels = await createImageBitmap(png, {imageOrientation:'flipY', colorSpaceConversion:'none'});
            const texture = new Texture(pixels);
            texture.needsUpdate = true;
            textures.push(texture);
        }
        const [map, normalMap, orm] = textures;
        map.colorSpace = SRGBColorSpace;
        for (const m of [mesh.material].flat()) m.dispose();
        mesh.material = new MeshStandardMaterial({
            map, normalMap, aoMap:orm, roughnessMap:orm, metalnessMap:orm, metalness:1,
        });
        mesh.material.normalScale.y = -1;  // Studio normal maps use DirectX -Y.

        const scene = new Scene();
        model.rotateOnWorldAxis(new Vector3(0, 1, 0), Math.PI);  // Undo the exporter's additional half turn.
        const bounds = new Box3().setFromObject(model, true);
        const size = bounds.getSize(new Vector3());
        const span = size.length();
        if (!Number.isFinite(span) || !span) throw new Error('모델 크기를 확인할 수 없어요.');
        model.position.sub(bounds.getCenter(new Vector3()));
        scene.add(model);
        const camera = new OrthographicCamera(-1, 1, 1, -1, span * .01, span * 10);
        camera.position.set(.94, .91, 2.64).multiplyScalar(span);
        renderer = new WebGLRenderer({alpha:true, antialias:true});
        renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
        renderer.toneMapping = AgXToneMapping;
        const room = new RoomEnvironment();
        const lighting = new PMREMGenerator(renderer);
        try {
            reflections = lighting.fromScene(room, .04, .1, 100, {size:64});
            scene.environment = reflections.texture;
            scene.environmentIntensity = .64;
        } finally {
            lighting.dispose();
            room.dispose();
        }
        const key = new DirectionalLight(0xffefd9, 2.45);
        key.position.set(-1,1.7,1.4);
        scene.add(key);

        const canvas = renderer.domElement;
        canvas.style.cssText = 'display:block;width:100%;height:100%;cursor:grab;background:linear-gradient(#ced9ea,#f3f6fb 74%,#dae2ed)';
        canvas.tabIndex = 0;
        canvas.setAttribute('aria-label','3D 모델 · 드래그 또는 방향키로 회전, 휠이나 + − 키로 확대 및 축소, Home으로 원래 시점');
        controls = new OrbitControls(camera, canvas);
        controls.minZoom = .5;
        controls.maxZoom = 5;
        controls.enablePan = false;
        const draw = () => renderer.render(scene, camera);
        controls.addEventListener('change', draw);
        canvas.onkeydown = event => {
            if (event.altKey || event.metaKey || event.ctrlKey) return;
            switch (event.key) {
                case 'ArrowLeft': controls.rotateLeft(.15); break;
                case 'ArrowRight': controls.rotateLeft(-.15); break;
                case 'ArrowUp': controls.rotateUp(.15); break;
                case 'ArrowDown': controls.rotateUp(-.15); break;
                case '=': case '+': controls.dollyIn(.88); break;
                case '-': controls.dollyOut(.88); break;
                case 'Home': controls.reset(); break;
                default: return;
            }
            event.preventDefault();
        };
        function resize() {
            const w = container.clientWidth, h = container.clientHeight;
            if (!w || !h) return;
            const scale = .59 * Math.max(Math.hypot(size.x, size.z) / w, Math.hypot(size.y, size.z) / h);
            camera.right = w * scale;
            camera.left = -camera.right;
            camera.top = h * scale;
            camera.bottom = -camera.top;
            camera.updateProjectionMatrix();
            renderer.setSize(w,h,false);
            draw();
        }
        container.append(canvas);
        resize();
        observer = new ResizeObserver(resize);
        observer.observe(container);
        return {dispose, reset:() => controls.reset()};
    } catch (error) {
        dispose();
        throw error;
    }
}
