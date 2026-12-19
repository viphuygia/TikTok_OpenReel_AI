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
            self.assertTrue(all(call.kwargs["radius"]==0 for call in seek.call_args_list))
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
