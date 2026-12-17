<template>
  <svg class="campus" viewBox="0 0 430 256" aria-hidden="true" preserveAspectRatio="xMaxYMax meet">
    <defs>
      <linearGradient id="night" x1="0" x2="0.9" y1="0" y2="0.7">
        <stop stop-color="#649fff" />
        <stop offset="1" stop-color="#1648d8" />
      </linearGradient>
      <linearGradient id="front" x1="0" x2="0.2" y1="0" y2="1">
        <stop stop-color="#e4f6ff" />
        <stop offset=".82" stop-color="#91c2ff" />
        <stop offset="1" stop-color="#719df9" />
      </linearGradient>
      <linearGradient id="side" x2=".35" y2="1">
        <stop stop-color="#7ab2ff" />
        <stop offset="1" stop-color="#366be3" />
      </linearGradient>
      <linearGradient id="top">
        <stop stop-color="#f3fdff" />
        <stop offset="1" stop-color="#a9d2ff" />
      </linearGradient>
      <linearGradient id="tree" x2=".6" y2=".9">
        <stop stop-color="#60ecdc" />
        <stop offset="1" stop-color="#167ccb" />
      </linearGradient>
      <linearGradient id="bolt" x2=".25" y2="1">
        <stop stop-color="#fffde1" />
        <stop offset=".5" stop-color="#ffde70" />
        <stop offset="1" stop-color="#ffbb1e" />
      </linearGradient>
      <radialGradient id="sky">
        <stop stop-color="#60dbff" stop-opacity=".76" />
        <stop offset="1" stop-color="#57cbff" stop-opacity="0" />
      </radialGradient>
      <g id="leaf">
        <path d="M0 2v19" stroke="#124dbb" stroke-width="2.8" stroke-linecap="round" />
        <path d="M-8 -1c-1-7 3-20 8-20s9 13 8 20C6 10-6 10-8-1" fill="url(#tree)" />
        <path d="M-6 -5q1-9 4-11" fill="none" stroke="#9afbea" stroke-width="1.5" stroke-linecap="round" />
      </g>
      <path id="shine" d="M0-6Q.7-.7 5 0 .7.7 0 6-.7.7-5 0-.7-.7 0-6" fill="#e9fcff" />
      <g id="cloud">
        <path d="M0 1q0-7 8-7c1-13 20-16 25-4q12-1 13 11Z" fill="#d2f6ff" opacity=".6" />
        <path d="M0 1h56" stroke="#d4efff" stroke-linecap="round" />
      </g>
    </defs>
    <circle cx="257" cy="147" r="183" fill="url(#sky)" />
    <g fill="none" stroke="#bfe8ff" stroke-width=".85">
      <path d="M78 211C7 161 96 58 263 38S445 75 398 135" opacity=".34" stroke-dasharray="3 5" />
      <path d="M19 207C134 256 303 210 437 83" opacity=".36" />
      <ellipse cx="266" cy="175" rx="163" ry="141" opacity=".11" />
      <ellipse cx="266" cy="175" rx="126" ry="113" opacity=".17" />
    </g>
    <use href="#cloud" x="114" y="97" opacity=".58" />
    <use href="#cloud" x="358" y="82" opacity=".52" />
    <g
      v-for="(star, i) of [
        [91, 145],
        [287, 31],
        [330, 97],
        [188, 66],
        [390, 139],
        [155, 37],
        [352, 56],
        [77, 201],
        [211, 19],
        [232, 114],
      ]"
      :key="i"
    >
      <use
        href="#shine"
        :transform="'translate(' + star + ') scale(' + (i % 3 === 0 ? 0.95 : 0.6) + ')'"
        :opacity="0.55 + 0.2 * (i % 3)"
      />
    </g>
    <path
      d="M55 236v-49h29v-23h26v37h14v-59h21v-14h25v71h156v-48h18v-23h23v63h9v-75h13v-9h13v9h7v43h23v99H55Z"
      fill="#9bc7ff"
      opacity=".17"
    />
    <g transform="translate(236 174)">
      <path d="m-159 30 164-59L181 23v12L9 106-159 43Z" fill="#1c48cb" />
      <path d="m-159 30 164-59L181 23 9 93Z" fill="url(#night)" stroke="#a1e8ff" stroke-width="1.5" />
      <path d="M-146 30 6-23 169 23 9 86Z" fill="#5d96ff" stroke="#addcff" stroke-width=".7" />
      <path d="M-85 44 14 9l105 27-102 36Z" fill="#88baff" />
      <path
        d="m-86 43 86 32 94-35M5 73l21 8M15 69l21 8M25 65l21 8M35 61l21 8"
        fill="none"
        stroke="#c6e4ff"
        stroke-width="1.3"
      />
    </g>
    <!-- A small isometric residence hall. Each facade has its own local coordinates. -->
    <g
      v-for="(block, k) in [
        { x: 264, y: 114, w: 88, d: 51, h: 94, n: 5 },
        { x: 157, y: 119, w: 78, d: 43, h: 87, n: 5 },
        { x: 225, y: 92, w: 73, d: 42, h: 137, n: 8 },
      ]"
      :key="k"
      :transform="'translate(' + block.x + ',' + block.y + ')'"
    >
      <g transform="skewY(-19)">
        <rect :width="block.w" :height="block.h" fill="url(#front)" />
        <rect x="3" :width="block.w - 6" :height="block.h - 4" fill="#c9e6ff" opacity=".27" />
        <g v-for="r in block.n" :key="r" :transform="'translate(0,' + (r * 15 - 6) + ')'">
          <g v-for="j in 5" :key="j">
            <rect
              :x="6 + ((j - 1) * (block.w - 8)) / 5"
              y="0"
              :width="(block.w - 8) / 5 - 4"
              height="9"
              rx=".6"
              fill="#5584df"
            />
            <rect
              :x="7 + ((j - 1) * (block.w - 8)) / 5"
              y="1"
              :width="(block.w - 8) / 5 - 5"
              height="8"
              :fill="(j * 2 + r + k) % 5 <= 1 ? '#ffea9b' : '#80bbfe'"
            />
            <path
              :d="'M' + (9.5 + ((j - 1) * (block.w - 8)) / 5) + ' 1v8'"
              stroke="#c0dcff"
              stroke-width=".8"
            />
          </g>
          <rect x="3" y="10" :width="block.w - 6" height="1.6" fill="#effbff" />
        </g>
        <rect x="1" :y="block.h - 5" :width="block.w - 1" height="5" fill="#5c92f1" />
        <rect x="-2" y="-1" height="5" :width="block.w + 4" fill="#b0d7ff" />
        <g v-if="k === 2">
          <path d="M21 137v-20h31v20" fill="#3061d6" />
          <path d="M28 137v-19m9 19v-19m9 19v-19" stroke="#86ccff" stroke-width="6" />
          <rect x="14" y="114" height="5" width="42" fill="#f0fbff" />
        </g>
      </g>
      <g transform="skewY(19)">
        <rect :x="-block.d" :width="block.d" :height="block.h" fill="url(#side)" />
        <g
          v-for="j in 3"
          :key="j"
          :transform="'translate(' + (-block.d + 6 + ((j - 1) * (block.d - 8)) / 3) + ',0)'"
        >
          <rect y="7" width="7" :height="block.h - 13" fill="#315ad0" opacity=".55" />
          <rect
            v-for="r in block.n"
            :key="r"
            x="0"
            :y="r * 15 - 6"
            width="7"
            height="9"
            :fill="(j + 3 * r + k) % 7 === 0 ? '#ffdc83' : '#77abfe'"
          />
        </g>
        <rect :x="-block.d - 2" y="-1" :width="block.d + 2" height="5" fill="#5a8df1" />
      </g>
      <path
        :d="
          'M0 -1l' +
          (block.w + 2) +
          ' ' +
          -block.w * 0.345 +
          ' ' +
          (-block.d - 2) +
          ' ' +
          -block.d * 0.345 +
          ' ' +
          (-block.w - 2) +
          ' ' +
          block.w * 0.345 +
          'Z'
        "
        fill="url(#top)"
      />
      <path
        :d="
          'M0 -5l' +
          (block.w - 9) +
          ' ' +
          -(block.w - 9) * 0.345 +
          ' ' +
          (-block.d + 9) +
          ' ' +
          -(block.d - 9) * 0.345 +
          ' ' +
          (-block.w + 9) +
          ' ' +
          (block.w - 9) * 0.345 +
          'Z'
        "
        fill="#8fbfff"
      />
      <g v-if="k !== 2" transform="translate(8 -18)">
        <path d="m0 0-15-5v-8l15 5z" fill="#4c7de3" />
        <path d="m0 0 25-8v-8L0-8Z" fill="#d5ecff" />
        <path d="m0-8 25-8-15-5-25 8Z" fill="white" />
      </g>
    </g>
    <g
      v-for="(tree, i) in [
        [107, 185],
        [135, 194],
        [156, 204],
        [183, 211],
        [311, 197],
        [339, 185],
        [364, 181],
        [386, 176],
        [287, 216],
        [199, 222],
      ]"
      :key="i"
      :transform="'translate(' + tree + ') scale(' + ((i % 3) * 0.17 + 0.7) + ')'"
    >
      <use href="#leaf" />
    </g>
    <path d="M30 151Q-5 228 189 243T453 102" fill="none" stroke="#b4edff" stroke-width="1.2" opacity=".5" />
    <circle cx="107" cy="231" r="3" fill="#e1ffff" />
    <circle cx="390" cy="190" r="2" fill="#fff" />
    <g transform="translate(235 38) rotate(6)">
      <circle r="31" fill="#aff6ff" opacity=".14" />
      <circle r="27" fill="#3b82ff" fill-opacity=".72" stroke="#afeaff" stroke-width="1" />
      <path d="M4-23-13 2l2 4h8l-2 15 3 2L15-1l-3-4H4l3-16Z" fill="#ed9c36" />
      <path
        d="M4-23-14 3H-3l-2 18L12-5H1Z"
        fill="url(#bolt)"
        stroke="#fff3b7"
        stroke-width="1.5"
        stroke-linejoin="round"
      />
    </g>
  </svg>
</template>
