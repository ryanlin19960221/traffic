from intersection.usage import box_usage
from intersection.legal import result_advice

BOX = [[0,0],[100,0],[100,100],[0,100]]


def detection(i,x,kind="motorcycle"):
    return i,kind,.95,(x-2,40,x+2,50)


def test_waiting_requires_continuous_stationary_track():
    records = [(t,[detection(1,40),detection(2,10+20*t)]) for t in range(5)]
    stats = box_usage(records,[BOX])[0]
    assert (stats["entered"],stats["stopped"],stats["peak"]) == (2,1,1)
    assert not box_usage(records[::2],[BOX])[0]["stopped"]
    assert not box_usage([(0,records[0][1]),(1,[]),(2,records[2][1])],[BOX])[0]["stopped"]


def test_distinct_boxes_and_crossing_advice():
    records = [(t,[detection(1,40),detection(2,210+20*t),detection(3,10+20*t,"car"),
                   detection(4,90-20*t,"bus")]) for t in range(5)]
    usage = box_usage(records,[BOX,[[x+200,y] for x,y in BOX],[[x+400,y] for x,y in BOX]])
    advice = {i["stage"]:i["text"] for i in result_advice(dict(box_usage=usage))}
    assert advice["保留"].startswith("W1")
    assert advice["移位"].startswith("W1")
    assert advice["檢討"].startswith("W2") and "主管機關" in advice["檢討"]
    assert advice["暫留"].startswith("W3")
    assert "15 公分" in advice["待轉框畫法"]


def test_overflow_prevents_removal_review():
    usage = box_usage([(0,[detection(1,50)])],[BOX])
    result = dict(box_usage=usage,metric_box="W1",summary=dict(confirmed_overflow_frames=1))
    stages = {item["stage"] for item in result_advice(result)}
    assert "保留並調整" in stages and "檢討" not in stages
