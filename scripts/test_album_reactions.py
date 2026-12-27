import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import best_photos as bp
from longform_vlog import _context_cues


class Album(unittest.TestCase):
    def _make_album(self):
        return bp.extract_best_photos(self.root,count=4,focus="scenic",min_score=0,
            count_mode="total",use_ai=False)["photos"]

    def test_cleanup_keeps_favorites_and_removes_only_selected_files(self):
        folder = bp._best_photos_dir(self.root)
        folder.mkdir(parents=True)
        rows = [{"filename": name, "selection": selection}
                for name, selection in (("keep.jpg", "favorite"), ("remove.jpg", "picked"),
                                        ("hidden.jpg", "hidden"))]
        for row in rows:
            (folder / row["filename"]).write_bytes(b"fixture")
        bp._write_manifest(self.root, {"photos": rows})
        picked = bp.delete_best_photo_selection(self.root, ["remove.jpg"], False)
        self.assertEqual(picked["deleted_count"], 1)
        self.assertTrue((folder / "hidden.jpg").exists())
        cleaned = bp.delete_best_photo_selection(self.root, [], True)
        self.assertEqual([row["filename"] for row in cleaned["photos"]], ["keep.jpg"])
        self.assertEqual([file.name for file in folder.glob("*.jpg")], ["keep.jpg"])

    def test_repair_compare_undo(self):
        rows=self._make_album()
        self.assertGreaterEqual(len(rows),3)
        for row in rows:
            row.pop("color_profile")
        a,b,c = rows[:3]
        a["selection"]="favorite"
        b["selection"]="hidden"
        c["privacy"]=True
        bp._write_manifest(self.root,dict(photos=rows))
        folder=bp._best_photos_dir(self.root)
        original={p["filename"]:(folder/p["filename"]).read_bytes() for p in rows}
        def frames(path,indices,vf):
            for idx in indices:
                yield idx,np.full((96,160,3),156,np.uint8)
        with patch.object(bp.pf,"hdr_filter",return_value="hdr"),patch.object(bp.pf,"frames",frames):
            res=bp.repair_album(self.root,undo=False,progress_cb=lambda *_:None)
        self.assertTrue(res["photos"][0]["before_hdr"])
        self.assertEqual(res["photos"][0]["selection"],"favorite")
        self.assertNotEqual((folder/a["filename"]).read_bytes(),original[a["filename"]])
        for p in (b,c):
            self.assertEqual((folder/p["filename"]).read_bytes(),original[p["filename"]])
        bp.repair_album(self.root,undo=True,progress_cb=lambda *_:None)
        for name,data in original.items():
            self.assertEqual((folder/name).read_bytes(),data)

    def test_curate_preserves_favorites_hidden_files_and_fails_closed(self):
        rows=self._make_album()
        for item,choice in zip(rows,["hidden","favorite"]):
            bp.mark_photo(self.root,item["filename"],choice)
        before=bp._manifest_path(self.root).read_bytes()
        opts=dict(count=1,min_score=0,focus="scenic",progress_cb=lambda *_:None)
        with patch.object(bp,"_select_with_ai",return_value=([],False,"","")):
            with self.assertRaises(ValueError):
                bp.curate_album(self.root,use_ai=True,**opts)
        self.assertEqual(before,bp._manifest_path(self.root).read_bytes())
        result=bp.curate_album(self.root,use_ai=False,**opts)
        self.assertEqual(len(rows),len(result["photos"]))
        choices=[p["selection"] for p in result["photos"]]
        for tag in ("hidden","favorite","picked"):
            self.assertEqual(choices.count(tag),1)

    def test_frame_budgets_and_color(self):
        samples=[bp.pf.probes(900,30,12,s) for s in ("fast","balanced","deep")]
        self.assertEqual([len(p) for p in samples],[12,36,60])
        for n in (1,2,7,48):
            self.assertTrue(all(0<=i<n for i in bp.pf.probes(n,30,24,"deep")))
        for trc in ("arib-std-b67","smpte2084","bt709",""):
            with patch.object(bp.pf,"probe_video_color_info",return_value=dict(color_transfer=trc,
                  pix_fmt="yuv420p10le",color_primaries="bt2020",color_space="bt2020nc")):
                self.assertEqual("tonemap=" in bp.pf.hdr_filter(self.clip),trc in ("arib-std-b67","smpte2084"))

    def test_group_quality_penalizes_second_blown_face(self):
        class Faces:
            def detect_boxes(self,*args,**kw):
                return [(10,10,50,50),(75,10,115,50)]
        img=np.random.default_rng(1).integers(20,225,(100,140,3),dtype=np.uint8)
        score=bp._score_candidate_frame(cv2,img,Faces(),"family")["local_score"]
        img[10:50,75:115]=255
        self.assertLess(bp._score_candidate_frame(cv2,img,Faces(),"family")["local_score"],score)

    def test_edited_jpeg_never_reextracted_from_raw(self):
        rows=self._make_album()
        item=rows[0]
        item.pop("color_profile")
        item.pop("privacy")
        bp._write_manifest(self.root,dict(photos=[item]))
        photo=bp._best_photos_dir(self.root)/item["filename"]
        cv2.imwrite(str(photo),np.full((96,160,3),10,np.uint8))
        old=photo.read_bytes()
        with patch.object(bp.pf,"hdr_filter",return_value="test"),patch.object(bp.pf,"frames",side_effect=AssertionError):
            result=bp.repair_album(self.root,undo=False,progress_cb=lambda *_:None)
        self.assertFalse(result["photos"][0].get("before_hdr"))
        self.assertEqual(photo.read_bytes(),old)

    def test_dashboard_album_job(self):
        import time
        from webapp import app as api
        self._make_album()
        key=self.root.name
        self.addCleanup(api.BEST_PHOTOS_JOBS.pop,key,None)
        with patch.object(api,"get_project_root",return_value=self.root),patch.object(api,"_ai_cli_available",return_value=False):
            payload=api.AlbumReviewReq(project_id=key,operation="curate",focus="scenic",min_score=0,count=1)
            res=api.api_album_review(payload)
            for _ in range(200):
                job=api._get_best_photos_job(key)
                if job["status"]!="running":
                    break
                time.sleep(.02)
            self.assertEqual(job["status"],"done",job)
            self.assertEqual(sum(p["selection"]=="picked" for p in bp.load_best_photos_state(self.root)["photos"]),1)

    def test_hdr_decode_and_nudge(self):
        import subprocess
        self.clip.unlink()
        self.clip=self.clip.with_suffix(".mov")
        subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","testsrc2=size=160x96:rate=12:duration=12",
            "-vf","setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc","-c:v","libx264","-x264-params","colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc","-pix_fmt","yuv420p10le","-color_trc","arib-std-b67","-color_primaries","bt2020",
            "-colorspace","bt2020nc",str(self.clip)],check=True)
        vf=bp.pf.hdr_filter(self.clip)
        self.assertIsNotNone(bp.pf._seek_times(self.clip,[124]))
        expected=list(bp.pf._decode(self.clip,[124],vf))[0][1]
        self.assertTrue(np.array_equal(expected,bp.pf.one(self.clip,124,vf)))
        with patch.object(bp,"_select_with_ai",side_effect=AssertionError):
            result=bp.extract_best_photos(self.root,speed="fast",count=1,focus="scenic",min_score=0,use_ai=True)
        row=result["photos"][0]
        self.assertEqual(row["color_profile"],bp.pf.PROFILE)
        self.assertEqual((row["width"],row["height"]),(160,96))
        other=bp.nudge_best_photo(self.root,row["filename"],-.15)["photos"][0]
        self.assertEqual(other["color_profile"],bp.pf.PROFILE)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        folder = self.root/"02_video_tho"
        folder.mkdir()
        self.clip = folder/"demo.mp4"
        video = cv2.VideoWriter(str(self.clip),cv2.VideoWriter_fourcc(*"mp4v"),12,(160,96))
        self.assertTrue(video.isOpened())
        for i in range(72):
            image = np.full((96,160,3),80+i,dtype=np.uint8)
            cv2.putText(image,str(i),(8,60),cv2.FONT_HERSHEY_SIMPLEX,2,(220,220,220),3)
            video.write(image)
        video.release()
        self.opts = dict(count=2,focus="scenic",count_mode="total",min_score=8,use_ai=True)

    def test_cached_frame_selection_and_favorites(self):
        def select(batch,**kw):
            self.assertTrue(bp._build_contact_sheets(batch))
            return [dict(id=c["cid"],score=9,reason="OK") for c in batch],True,"mock",""
        with patch.object(bp,"_select_with_ai",side_effect=select), patch.object(
                bp,"_extract_sharpest_near_frame",wraps=bp._extract_sharpest_near_frame) as seek:
            first=bp.extract_best_photos(self.root,**self.opts)
            self.assertEqual(first["new_count"],2)
            self.assertEqual(first["reserve_count"],1)
            self.assertTrue(all(call.kwargs["radius"]>=3 for call in seek.call_args_list))
            name=first["photos"][0]["filename"]
            bp.mark_photo(self.root,name,"favorite")
            with patch.object(bp,"_score_candidate_frame",side_effect=AssertionError):
                bp.extract_best_photos(self.root,save_mode="replace_all",**self.opts)
            with zipfile.ZipFile(bp.build_best_photos_zip(self.root,True)) as z:
                self.assertEqual(z.namelist(),[name])

    def test_no_below_threshold_fallback(self):
        with patch.object(bp,"_select_with_ai",return_value=([],False,"local","offline")):
            for mode in ("total","per_video"):
                result=bp.extract_best_photos(self.root,**dict(self.opts,count_mode=mode,min_score=9.5))
                self.assertEqual(result["new_count"],0)
        self.assertFalse(bp._parse_ai_picks_json('{"picks":[{"id":1,"score":null}]}'))

    def test_late_clip_can_win(self):
        rows=[dict(cid=i,clip_rel=str(i),timestamp_sec=1,video_path=self.clip,frame_idx=12,
                   clip_name="demo.mp4",local_score=.8) for i in range(1,41)]
        def select(batch,**kw):
            return [dict(id=c["cid"],score=10 if c["cid"]==40 else 8) for c in batch],True,"mock",""
        with patch.object(bp,"_select_with_ai",side_effect=select),patch.object(
                bp,"_collect_candidates",return_value=(rows,False)):
            album=bp.extract_best_photos(self.root,**self.opts)
            self.assertEqual(album["photos"][0]["clip_rel"],"40")

    def test_batched_multi_clip_calls_ai_once_for_four_clips(self):
        vids = [(self.clip, f"clip_{i}.mp4") for i in range(1, 5)]
        ai_calls = []

        def fake_collect(group, **kw):
            rel = group[0][1]
            cands = [
                dict(cid=j, clip_rel=rel, timestamp_sec=1 + j, video_path=self.clip,
                     frame_idx=12, clip_name=rel, local_score=0.75 + j * 0.02)
                for j in range(1, 4)
            ]
            return cands, False

        def fake_select(batch, **kw):
            ai_calls.append((len(batch), kw.get("per_clip_target"), dict(kw.get("clip_groups") or {})))
            picks = [dict(id=cids[0], score=7.8, reason="Ổn áp") for cids in (kw.get("clip_groups") or {}).values()]
            return picks, True, "mock", ""

        with patch.object(bp, "_collect_source_videos", return_value=vids), \
             patch.object(bp, "_collect_candidates", side_effect=fake_collect), \
             patch.object(bp, "_select_with_ai", side_effect=fake_select):
            res = bp.extract_best_photos(
                self.root, count=1, count_mode="best_per_video",
                min_score=6.5, focus="scenic", use_ai=True,
            )
        self.assertEqual(len(ai_calls), 1)
        self.assertEqual(ai_calls[0][0], 12)
        self.assertEqual(ai_calls[0][1], 2)
        self.assertEqual(len(ai_calls[0][2]), 4)
        self.assertEqual(res["new_count"], 4)

    def test_soft_floor_reserve_when_min_score_low_vs_strict(self):
        cands = [dict(cid=1, clip_rel="demo.mp4", timestamp_sec=1.0, video_path=self.clip,
                      frame_idx=12, clip_name="demo.mp4", local_score=0.45)]
        with patch.object(bp, "_collect_candidates", return_value=(cands, False)), \
             patch.object(bp, "_select_with_ai", return_value=([], True, "mock", "")):
            soft = bp.extract_best_photos(
                self.root, count=1, count_mode="best_per_video",
                min_score=6.5, focus="scenic", use_ai=True,
            )
            self.assertEqual(soft["reserve_count"], 1)
            self.assertEqual(len(soft["photos"]), 1)
            self.assertEqual(soft["photos"][0]["selection"], "reserve")

            strict = bp.extract_best_photos(
                self.root, count=1, count_mode="best_per_video",
                min_score=9.5, focus="scenic", use_ai=True,
            )
            self.assertEqual(strict["new_count"], 0)

    def test_dedupe_album_tags_identical_and_keeps_distinct(self):
        out_dir = bp._best_photos_dir(self.root)
        out_dir.mkdir(parents=True, exist_ok=True)
        # Base gradient image (two copies with slightly different brightness)
        xs = np.linspace(0, 255, 160, dtype=np.uint8)
        base = np.tile(xs, (96, 1))
        img_a = np.dstack([base, base, np.flipud(base)])
        img_b = np.clip(img_a.astype(np.int16) + 5, 0, 255).astype(np.uint8)
        # Visually distinct checkerboard image
        grid = np.indices((96, 160)).sum(axis=0) // 16 % 2 * 255
        img_c = np.dstack([grid, 255 - grid, grid]).astype(np.uint8)
        cv2.imwrite(str(out_dir / "a.jpg"), img_a)
        cv2.imwrite(str(out_dir / "b.jpg"), img_b)
        cv2.imwrite(str(out_dir / "c.jpg"), img_c)
        bp._write_manifest(self.root, {"photos": [
            {"filename": "a.jpg", "score": 9.0, "selection": "picked"},
            {"filename": "b.jpg", "score": 7.5, "selection": "picked"},
            {"filename": "c.jpg", "score": 8.0, "selection": "picked"},
        ]})
        res = bp.dedupe_album(self.root, threshold=10)
        self.assertEqual(res["duplicate_count"], 1)
        by_name = {p["filename"]: p for p in res["photos"]}
        self.assertNotIn("similar_to", by_name["a.jpg"])
        self.assertEqual(by_name["b.jpg"].get("similar_to"), "a.jpg")
        self.assertNotIn("similar_to", by_name["c.jpg"])
        self.assertTrue((out_dir / "b.jpg").is_file())


class Reactions(unittest.TestCase):
    def test_context(self):
        item = dict(id="custom:a.png",url="/assets/stickers/a.png",effect="wiggle",
                    reaction=dict(triggers="cà phê",avoid="buồn"))
        def plan(title="",busy=()):
            return _context_cues([],dict(chapter_title=title),0,60,"rich",
                [(9,11,"mua cà phê"),(14,16,"thêm cà phê"),(38,40,"uống cà phê")],
                [item],busy,{},"vlog_genz")
        self.assertEqual(sum("reactionSrc" in c for c in plan()),2)
        self.assertFalse(any("reactionSrc" in c for c in plan("Đám giỗ")))
        self.assertFalse(any("reactionSrc" in c for c in plan("Buồn")))
        self.assertFalse(any("reactionSrc" in c for c in plan(busy=[(0,60)])))

    def test_short_props_are_saved_with_reaction(self):
        import json
        import remotion_renderer as rr
        item = dict(id="custom:a.png",url="/assets/stickers/a.png",effect="wiggle",
                    reaction=dict(triggers="cà phê",avoid=""))
        words = [dict(start=9,end=9.5,word="cà"),dict(start=9.5,end=10,word="phê")]
        with tempfile.TemporaryDirectory() as root, patch.object(rr,"FILE_REMOTION_PROPS",Path(root)/"props.json"), \
             patch("longform_vlog.reaction_library",return_value=[item]), \
             patch("longform_vlog._sync_lottie_stickers_to_remotion_public") as sync:
            for engine in ("remotion_classic","hyperframes"):
                rr._save_video_props({},dict(sticker_reactions="auto"),words,30,"normal",engine)
                events=json.loads(rr.FILE_REMOTION_PROPS.read_text("utf8")).get("reactionEvents",[])
                self.assertEqual([e["at_sec"] for e in events],[9] if engine=="remotion_classic" else [])
            sync.assert_called_once()

    def test_density_and_overlap(self):
        rows=[(i,i+1,t) for i,t in enumerate(["mưa","xe đi","ăn","trà sữa","tiền","biển"]*50)]
        counts=[]
        for mode in ("subtle","normal","rich","meme"):
            cues=_context_cues([],{},0,300,mode,rows,[],[],{},"vlog_genz")
            counts.append(len(cues))
            for a,b in zip(cues,cues[1:]):
                self.assertLessEqual(a["at_sec"]+a["duration_sec"]+.75,b["at_sec"])
        self.assertEqual(counts,sorted(set(counts)))
