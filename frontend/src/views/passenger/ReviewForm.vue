<script setup lang="ts">
import type { useReview } from "./useReview";
defineProps<{
  review: ReturnType<typeof useReview>;
  driver?: string | null;
  disabled: boolean;
}>();
</script>

<template>
  <form @submit.prevent="review.submit">
    <fieldset :disabled="disabled || review.busy || review.retry">
      <legend>给{{ driver || "本次司机" }}的服务打分</legend>
      <div class="stars">
        <label v-for="n in 5" :key="n">
          <input
            type="radio"
            name="score"
            :value="n"
            v-model="review.score"
            :aria-label="n + ' 星'"
            required
          />
          <span aria-hidden="true" :class="{ selected: n <= review.score }"
            >★</span
          >
        </label>
      </div>
      <small aria-live="polite">{{
        review.score
          ? review.score.toFixed(1) + " / 5.0"
          : "请选择 1 至 5 星，满分 5.0"
      }}</small>
      <label class="feedback"
        >文字评价（选填）
        <textarea
          v-model="review.content"
          rows="3"
          placeholder="分享这次乘车体验"
          :aria-invalid="review.length > 1000"
          aria-describedby="review-hint"
        />
      </label>
      <small :class="{ warning: review.length > 1000 }"
        >{{ review.length }}/1000 字{{
          review.length > 1000 ? "，请缩短评价" : ""
        }}</small
      >
    </fieldset>
    <small id="review-hint"
      >匿名评价，每单一次。司机可看到评分和评语，请勿在评语中填写个人信息。</small
    >
    <p v-if="review.error" class="warning" role="alert">{{ review.error }}</p>
    <button
      class="primary"
      type="submit"
      :disabled="disabled || review.busy || !review.valid"
    >
      {{
        review.busy ? "提交中…" : review.retry ? "重试原评价请求" : "提交评价"
      }}
    </button>
  </form>
</template>

<style scoped>
fieldset {
  border: 0;
  padding: 0;
  margin: 12px 0 4px;
  min-width: 0;
}
legend {
  padding: 0;
}
.stars {
  display: flex;
  max-width: 220px;
}
.stars label {
  position: relative;
  flex: 1;
  text-align: center;
}
input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
  margin: 0;
}
input:focus-visible + span {
  outline: 2px solid #106451;
  border-radius: 6px;
}
.stars span {
  display: block;
  color: #becdc9;
  font-size: 30px;
  line-height: 44px;
}
.stars .selected {
  color: #b36a09;
}
.feedback {
  display: block;
  margin: 10px 0 0;
}
textarea {
  display: block;
  width: 100%;
  resize: vertical;
  padding: 8px;
  margin: 4px 0;
  border: 1px solid #b4cac2;
  border-radius: 8px;
  color: inherit;
  font: inherit;
}
small {
  display: block;
  color: #536a64;
}
form .warning {
  color: #9e3921;
}
button {
  margin-top: 12px;
}
</style>
